import os

import pytest

os.environ["ZHIKE_AUTO_CLASS"] = "0"

from app import course, kb, mentor


@pytest.fixture(autouse=True)
def _isolate_files(monkeypatch, tmp_path):
    """测试不要写真实的 data/uploads/ 下的文件（知识库命中、企业导师、课程设置）"""
    monkeypatch.setattr(kb, "STATE", tmp_path / "kb_state.json")
    monkeypatch.setattr(mentor, "PATH", tmp_path / "mentor.json")
    monkeypatch.setattr(course, "PATH", tmp_path / "course.json")
