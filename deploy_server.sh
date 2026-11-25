#!/usr/bin/env bash
# 知课 AI 实训平台 · Linux 服务器一键部署（Ubuntu / Debian，root 运行）
#   用法：bash deploy_server.sh            默认端口 8000
#         PORT=8090 bash deploy_server.sh   换端口
# 重复运行即升级：老师的设置、上传的资料和口令（backend/.env）会保留。
set -euo pipefail

APP=/opt/zhike
PORT="${PORT:-8000}"
SRC="$(cd "$(dirname "$0")" && pwd)"
say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m[错误] %s\033[0m\n' "$*"; exit 1; }

[ "$(id -u)" = 0 ] || die "请用 root 运行"
[ -f "$SRC/backend/app/main.py" ] || die "请在解压后的平台目录里运行本脚本"

say "1/6 检查系统依赖（python3-venv）"
if python3 -c 'import ensurepip, venv' 2>/dev/null; then
  echo "已安装，跳过"
elif command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq python3 python3-venv python3-pip >/dev/null
else
  command -v python3 >/dev/null || die "没有 python3，且不是 apt 系统，请先手动安装 Python 3.10+"
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || die "需要 Python 3.10 或以上"

say "2/6 检查端口 $PORT"
systemctl stop zhike 2>/dev/null || true
if ss -ltn "( sport = :$PORT )" | grep -q LISTEN; then
  die "端口 $PORT 已被其他程序占用。请换一个端口重新运行：PORT=8090 bash $0"
fi

say "3/6 复制程序到 $APP（保留原有设置和资料）"
if [ -d "$APP" ]; then
  rm -rf "$APP.old"
  mv "$APP" "$APP.old"
fi
cp -a "$SRC" "$APP"
rm -rf "$APP/.git" "$APP/backend/.venv"
if [ -d "$APP.old" ]; then
  [ -f "$APP.old/backend/.env" ] && cp -a "$APP.old/backend/.env" "$APP/backend/.env"
  [ -d "$APP.old/backend/data/uploads" ] && mkdir -p "$APP/backend/data/uploads" && cp -a "$APP.old/backend/data/uploads/." "$APP/backend/data/uploads/"
  # 实训原始数据（付费课程资料，不进 git）：新目录里没有就沿用旧的
  [ -d "$APP.old/backend/data/cailian_raw" ] && [ ! -d "$APP/backend/data/cailian_raw" ] && cp -a "$APP.old/backend/data/cailian_raw" "$APP/backend/data/"
  # 依赖清单没变就沿用旧的运行环境，不重新安装
  if [ -x "$APP.old/backend/.venv/bin/uvicorn" ] && cmp -s "$APP.old/backend/requirements.txt" "$APP/backend/requirements.txt"; then
    mv "$APP.old/backend/.venv" "$APP/backend/.venv"
    REUSE=1
  fi
fi

if [ "${REUSE:-0}" = 1 ]; then
  say "4/6 依赖清单没有变化，沿用原运行环境"
else
  say "4/6 安装 Python 依赖（约 1–3 分钟）"
  python3 -m venv "$APP/backend/.venv"
  PIP="$APP/backend/.venv/bin/pip"
  "$PIP" install -q --upgrade pip >/dev/null 2>&1 || true
  if ! "$PIP" install -q -r "$APP/backend/requirements.txt"; then
    echo "默认源失败，改用清华镜像…"
    "$PIP" install -q -r "$APP/backend/requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
  fi
fi

say "5/6 生成口令并配置开机自启"
ENV="$APP/backend/.env"
gen() { python3 -c "import secrets; a='abcdefghjkmnpqrstuvwxyz23456789'; print(''.join(secrets.choice(a) for _ in range($1)))"; }
touch "$ENV"
grep -q '^ACCESS_CODE=.\+' "$ENV" || { sed -i '/^ACCESS_CODE=/d' "$ENV"; echo "ACCESS_CODE=$(gen 6)" >> "$ENV"; }
grep -q '^TEACHER_CODE=.\+' "$ENV" || { sed -i '/^TEACHER_CODE=/d' "$ENV"; echo "TEACHER_CODE=$(gen 8)" >> "$ENV"; }
chmod 600 "$ENV"

id zhike >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin zhike
chown -R zhike:zhike "$APP"

cat > /etc/systemd/system/zhike.service <<UNIT
[Unit]
Description=Zhike AI training platform
After=network.target

[Service]
User=zhike
# 页面上的时间（时间线、通知、导出日期）一律按北京时间显示，不受服务器所在时区影响
Environment=TZ=${TZ_NAME:-Asia/Shanghai}
WorkingDirectory=$APP/backend
ExecStart=$APP/backend/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port $PORT
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now zhike >/dev/null 2>&1

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow "$PORT"/tcp >/dev/null && echo "已在 ufw 防火墙放行 $PORT 端口"
fi

say "6/6 检查服务"
code=000
for _ in $(seq 1 20); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/health" || true)
  [ "$code" = 401 ] || [ "$code" = 200 ] && break
  sleep 1
done
[ "$code" = 401 ] || [ "$code" = 200 ] || { journalctl -u zhike -n 30 --no-pager; die "服务没有正常启动，日志见上方"; }
rm -rf "$APP.old"

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
A=$(grep '^ACCESS_CODE=' "$ENV" | cut -d= -f2-)
T=$(grep '^TEACHER_CODE=' "$ENV" | cut -d= -f2-)
cat <<DONE

============================================================
 部署完成，平台已设为开机自启
 教师端：http://服务器公网IP:$PORT/
 学生端：http://服务器公网IP:$PORT/#s-portal
   （本机检测到的地址是 $IP，云服务器请换成公网 IP）
 访问口令：$A      （发给老师和学生）
 教师口令：$T    （只给老师）
 口令保存在 $ENV，修改后执行 systemctl restart zhike
 打不开网页时：到云服务器控制台「安全组 / 防火墙」放行 TCP $PORT
 常用命令：systemctl status zhike   journalctl -u zhike -f
============================================================
DONE
