"""Render contact sheets and record PDF page counts and text bounds."""
import argparse
import math
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

EXPECTED = {"atlantis":None,"supervisor":13,"study_guide":None,"supplement":None,"one_page":1}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdfs",type=Path)
    parser.add_argument("proofs",type=Path)
    args=parser.parse_args()
    args.proofs.mkdir(parents=True,exist_ok=True)
    for name,wanted in EXPECTED.items():
        with pymupdf.open(args.pdfs/f"{name}.pdf") as doc:
            assert wanted is None or len(doc)==wanted,(name,len(doc))
            cols = 3
            sheet=Image.new("RGB",(1050,math.ceil(len(doc)/cols)*280),"#eeeeee")
            pen=ImageDraw.Draw(sheet)
            for i,page in enumerate(doc):
                content=page.get_text().strip()
                assert content and "??" not in content,(name,i)
                for block in page.get_text("blocks"):
                    assert block[0] >= -1 and block[1] >= -1
                    assert block[2] <= page.rect.width+1 and block[3] <= page.rect.height+1,(name,i)
                scale=min(325/page.rect.width,249/page.rect.height)
                pix=page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),alpha=False)
                thumb=Image.frombytes("RGB",[pix.width,pix.height],pix.samples)
                x,y=i%cols*350,i//cols*280
                sheet.paste(thumb,(x+(350-pix.width)//2,y+20))
                pen.text((x+13,y+4),f"{name} {i+1}",fill="#193454")
            sheet.save(args.proofs/f"{name}.png")
            print(name,len(doc))

if __name__=="__main__":
    main()
