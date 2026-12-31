"""Editable text drafts, PDF/DOCX import and real styled DOCX export."""
import io,zipfile,html,re
from xml.etree import ElementTree as ET
NS="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
TEMPLATES={"classic":{"font":"Calibri","accent":"203A4F","size":22,"margin":1080},"modern":{"font":"Aptos","accent":"167769","size":22,"margin":900},"compact":{"font":"Arial","accent":"222222","size":20,"margin":720}}
def read_resume(filename,raw):
    if len(raw)>8_000_000:raise ValueError("Resume is larger than 8 MB.")
    name=filename.lower()
    if name.endswith((".txt",".md")):return raw.decode("utf-8-sig")
    if name.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                item=z.getinfo("word/document.xml")
                if item.file_size>4_000_000:raise ValueError("DOCX too large.")
                root=ET.fromstring(z.read(item))
            ns={"w":NS}
            return "\n".join("".join(t.text or "" for t in p.findall(".//w:t",ns)) for p in root.findall(".//w:p",ns))
        except (KeyError,zipfile.BadZipFile,ET.ParseError):raise ValueError("Invalid DOCX file.")
    if name.endswith(".pdf"):
        try:from pypdf import PdfReader
        except ImportError:raise ValueError("For PDF import, install the optional dependency using install-pdf-support.bat, or paste the extracted text.")
        reader=PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:raise ValueError("Unlock the PDF before importing.")
        text="\n".join(page.extract_text() or "" for page in reader.pages[:100])
        if not text.strip():raise ValueError("No selectable PDF text found. Use OCR separately or paste the text.")
        return text
    raise ValueError("Use TXT, MD, DOCX, or text-based PDF.")

def lines(text):
    for i,line in enumerate(text.splitlines()):
        s=re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",line).strip()
        if not s:continue
        if s.startswith("#"):yield "heading",s.lstrip("# ").strip()
        elif re.match(r"^[-*•]\s",s):yield "bullet",s[2:].strip()
        else:yield ("name" if i==0 and len(s)<80 else "body"),s

def make_docx(text,template="classic"):
    if not text.strip():raise ValueError("Resume is empty.")
    if template not in TEMPLATES:raise ValueError("Invalid template.")
    t=TEMPLATES[template];esc=lambda s:html.escape(s,quote=False)
    paragraphs=[]
    for kind,line in lines(text):
        size=t["size"] if kind in ("body","bullet") else 28 if kind=="heading" else 38
        color=t["accent"] if kind in ("heading","name") else "202124"
        bold="<w:b/>" if kind in ("heading","name") else ""
        before=180 if kind=="heading" else 0
        after=90 if kind=="heading" else 50
        indent='<w:ind w:left="260" w:hanging="180"/>' if kind=="bullet" else ""
        keep='<w:keepNext/>' if kind in ("heading","name") else ""
        paragraphs.append(f'<w:p><w:pPr>{keep}{indent}<w:spacing w:before="{before}" w:after="{after}"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="{t["font"]}" w:hAnsi="{t["font"]}"/><w:color w:val="{color}"/><w:sz w:val="{size}"/>{bold}</w:rPr><w:t xml:space="preserve">{esc("• "+line if kind=="bullet" else line)}</w:t></w:r></w:p>')
    m=t["margin"]
    doc=f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{NS}"><w:body>{"".join(paragraphs)}<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="{m}" w:right="{m}" w:bottom="{m}" w:left="{m}"/></w:sectPr></w:body></w:document>'
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml",doc)
    return stream.getvalue()
