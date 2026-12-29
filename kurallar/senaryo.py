"""Türkçe ve İngilizce sahne başlıklarını onaysız bir taslağa taşır."""
import argparse
from pathlib import Path
import json, subprocess, sys, zipfile, xml.etree.ElementTree as ET

def source(path):
    ext=path.suffix.casefold()
    if ext in ('.txt','.md','.fountain'):
        return path.read_text(encoding='utf-8-sig')
    if ext=='.docx':
        with zipfile.ZipFile(path) as z:
            info=z.getinfo('word/document.xml')
            if info.file_size>60_000_000:
                raise ValueError('Belge çok büyük.')
            root=ET.fromstring(z.read(info))
        return '\n'.join(''.join(t.text or '' for t in p.findall('.//{*}t')) for p in root.findall('.//{*}p'))
    if ext=='.fdx':
        root=ET.parse(path)
        return [s for p in root.findall('.//{*}Paragraph') if p.get('Type')=='Scene Heading' and (s:=''.join(t.text or '' for t in p.findall('.//{*}Text')).strip())]
    if ext=='.pdf':
        from pypdf import PdfReader
        doc=PdfReader(path)
        return '\n'.join(p.extract_text() or '' for p in doc.pages)
    raise ValueError('TXT, MD, Fountain, FDX, DOCX veya metin katmanlı PDF gerekli.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('senaryo',type=Path)
    a=ap.parse_args()
    data=source(a.senaryo)
    cli=Path(__file__).resolve().with_name('kontrol.js')
    result=subprocess.run(['node',str(cli),'senaryo','-'],input=data if isinstance(data,str) else '',check=True,text=True,encoding='utf-8',capture_output=True)
    d=json.loads(result.stdout)
    d['c']['sourceFile']=a.senaryo.name
    d['c']['v']['source']=a.senaryo.name
    if isinstance(data,list):
        d['c']['scenes']=[dict(id=f'S{n:03d}',name=value) for n,value in enumerate(data,1)]
    print('Algılanan başlık sayısı',len(d['c']['scenes']),file=sys.stderr)
    print('Kayıt taslaktır. Kaynak metinle karşılaştırın ve eksikleri tamamlayın.',file=sys.stderr)
    print(json.dumps(d,ensure_ascii=False,indent=2))
if __name__=='__main__':
    try:
        main()
    except Exception as error:
        print('Taslak çıkarılamadı.',str(error),file=sys.stderr)
        sys.exit(1)

