"""Render the shared title glyphs with bilinear resampling and thresholding."""
import argparse
from pathlib import Path
from PIL import Image

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,required=True)
    w=parser.parse_args().workspace
    root=w/'image-pc98/GENM1.NSX'
    draft=Image.open(root/'TITLE/TITLE.imagegen.png').convert('RGB')
    upper=draft.crop((0,0,draft.width,round(draft.height*.8)))
    silhouette=Image.new('L',upper.size)
    silhouette.putdata([255 if max(rgb)>75 else 0 for rgb in upper.getdata()])
    yellow=Image.new('L',upper.size)
    yellow.putdata([255 if r>210 and g>185 and b<110 else 0 for r,g,b in upper.getdata()])
    active=[x for x in range(upper.width) if silhouette.crop((x,0,x+1,upper.height)).getbbox()]
    runs=[]
    for x in active:
        if not runs or x>runs[-1][-1]+1:runs.append([x])
        else:runs[-1].append(x)
    assert len(runs)==4,len(runs)
    sources={'IN':0,'JYU':1,'GEN':2,'MU':3}
    for name in ['TITLE','IN','JYU','GEN','MU']:
        folder=root/name
        original=Image.open(folder/f'{name}.jpn.png')
        result=original.copy()
        if name=='TITLE':
            shape=silhouette.resize((original.width,149),Image.Resampling.BILINEAR).point(lambda p:255 if p>=128 else 0)
            edge=yellow.resize((original.width,149),Image.Resampling.BILINEAR).point(lambda p:255 if p>=96 else 0)
            for y in range(149):
                for x in range(original.width):result.putpixel((x,y),14 if edge.getpixel((x,y)) else 10 if shape.getpixel((x,y)) else 0)
            assert result.crop((0,149,original.width,original.height)).tobytes()==original.crop((0,149,original.width,original.height)).tobytes()
        else:
            run=runs[sources[name]]
            glyph=silhouette.crop((run[0],0,run[-1]+1,silhouette.height))
            glyph=glyph.crop(glyph.getbbox())
            mask=glyph.resize(original.size,Image.Resampling.BILINEAR).point(lambda p:10 if p>=128 else 0)
            result.putdata(mask.getdata())
        for path in [folder/f'{name}.kor.png',w/'binary_inputs-pc98'/f'GENM1.NSX__{name}.kor.png']:
            result.save(path)
            check=Image.open(path)
            assert check.mode=='P' and check.size==original.size and check.getpalette()==original.getpalette()
        print(name,'bilinear + threshold; shared title glyph source')

if __name__=='__main__':main()
