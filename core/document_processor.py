"""
core/document_processor.py - 文档解析与文本切片

负责：
  - 解析多种文件格式（TXT、Markdown、PDF）为纯文本
  - 将长文本按可配置的 chunk_size / overlap 切分为适合 Embedding 的片段
  - 为每个片段附加来源元数据（文件名、页码/段号等）
"""
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


# ============================================================
# 文本切片器
# ============================================================

def chunk_text(
    text: str,
    chunk_size: int = 500,
    chunk_overlap: int = 50,
) -> list[str]:
    """
    将长文本按段落优先、字符数兜底的策略切分为片段。

    优先在段落换行处切断；段落本身超过 chunk_size 时回退到句子级切割。

    Args:
        text:          源文本
        chunk_size:    每片段的最大字符数
        chunk_overlap: 相邻片段之间的重叠字符数

    Returns:
        切片列表（每片段已去除首尾空白）
    """
    if not text or not text.strip():
        return []

    # 先按双换行切分段落
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        # 如果当前累积 + 新段落不超限，直接追加
        if len(current) + len(para) + 2 <= chunk_size:
            current = f"{current}\n\n{para}" if current else para
        else:
            # 当前累积不为空，先存入
            if current:
                chunks.append(current)

            # 如果单个段落本身超过 chunk_size，需进一步切割
            if len(para) > chunk_size:
                sub_chunks = _split_long_paragraph(para, chunk_size, chunk_overlap)
                chunks.extend(sub_chunks)
                current = ""
            else:
                current = para

    if current:
        chunks.append(current)

    # 应用 overlap：在每个 chunk 的头部拼接上一个 chunk 的尾部
    if chunk_overlap > 0 and len(chunks) > 1:
        overlapped: list[str] = [chunks[0]]
        for i in range(1, len(chunks)):
            prev_tail = chunks[i - 1][-chunk_overlap:]
            overlapped.append(f"{prev_tail}…{chunks[i]}")
        chunks = overlapped

    return chunks


def _split_long_paragraph(text: str, chunk_size: int, overlap: int) -> list[str]:
    """将超长段落按句子级别切割。"""
    # 按中英文句号、问号、感叹号切分
    import re
    sentences = re.split(r'(?<=[。！？.!?\n])', text)

    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        if not sentence.strip():
            continue
        if len(current) + len(sentence) <= chunk_size:
            current += sentence
        else:
            if current:
                chunks.append(current.strip())
            # 单句超过 chunk_size：硬切
            if len(sentence) > chunk_size:
                for start in range(0, len(sentence), chunk_size - overlap):
                    chunks.append(sentence[start:start + chunk_size].strip())
                current = ""
            else:
                current = sentence

    if current.strip():
        chunks.append(current.strip())

    return chunks


# ============================================================
# 文件解析器
# ============================================================

async def parse_file(file_path: Path, filename: str) -> str:
    """
    根据文件扩展名解析文件为纯文本。

    支持格式：.txt / .md / .pdf

    Args:
        file_path: 本地临时文件路径
        filename:  原始文件名（用于判断扩展名）

    Returns:
        解析后的纯文本内容

    Raises:
        ValueError: 不支持的文件格式
    """
    ext = Path(filename).suffix.lower()

    if ext in (".txt", ".md", ".markdown"):
        return _parse_text_file(file_path)

    if ext == ".pdf":
        return _parse_pdf_file(file_path)

    raise ValueError(f"不支持的文件格式: {ext}（支持 .txt / .md / .pdf）")


def _parse_text_file(file_path: Path) -> str:
    """解析纯文本文件。"""
    # 尝试多种编码
    for encoding in ("utf-8", "utf-8-sig", "gbk", "latin-1"):
        try:
            return file_path.read_text(encoding=encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    raise ValueError("无法识别文件编码")


def _parse_pdf_file(file_path: Path) -> str:
    """解析 PDF 文件为纯文本。"""
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ImportError(
            "解析 PDF 需要安装 pypdf：pip install pypdf"
        )

    reader = PdfReader(str(file_path))
    pages: list[str] = []

    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if text.strip():
            pages.append(f"[第{i + 1}页]\n{text.strip()}")

    if not pages:
        raise ValueError("PDF 文件无法提取到有效文本内容")

    return "\n\n".join(pages)
