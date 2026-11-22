"""老版 .xls、改了扩展名的文件都能上传"""
import os
from pathlib import Path

os.environ.setdefault("ZHIKE_ACCESS", "")
from fastapi.testclient import TestClient  # noqa: E402

from app import free  # noqa: E402
from app.cleaning import read_excel_any  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
FIX = Path(__file__).parent / "fixtures"


def test_upload_real_xls():
    sid = c.post("/api/session", json={"name": "测试xls"}).json()["sid"]
    files = [("files", (p.name, p.read_bytes(), "application/vnd.ms-excel")) for p in sorted(FIX.glob("*.xls"))]
    r = c.post("/api/upload", data={"sid": sid}, files=files)
    assert r.status_code == 200, r.text
    assert r.json()["rows"] == 18


def test_xlsx_renamed_to_xls_and_text_export():
    raw = next((Path(__file__).parents[1] / "data" / "sample").glob("*明细.xlsx")).read_bytes()
    assert len(read_excel_any(raw)) == 18                       # 真 xlsx 被改成 .xls
    fake = "原材料\t采购数量\n导丝\t100\n球囊\t50\n".encode("gbk")   # 财务软件导出的“假 xls”
    assert list(read_excel_any(fake)["采购数量"]) == [100, 50]


def test_free_reads_xls():
    p = next(FIX.glob("*明细.xls"))
    sheets = free._read(p.name, p.read_bytes())
    assert len(next(iter(sheets.values()))) == 19   # 表头 + 18 行
