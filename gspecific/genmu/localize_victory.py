from pathlib import Path
import json
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from scipy import ndimage

w=Path(r'C:\work_han\workspace4');root=w/'image-pc98/GENM1.NSX';inputs=w/'binary_inputs-pc98'
images=[Image.open(root/n/f'{n}.jpn.png') for n in ['END1_1','END1_2']]
a,b=[np.array(im) for im in images]
old_text=b==3
text_extent=ndimage.binary_dilation(old_text,structure=np.ones((5,5)))
silhouette=(b==0)&~text_extent
labels,count=ndimage.label(silhouette)
sizes=np.bincount(labels.ravel());keep=sizes>80;keep[0]=False
foreground=ndimage.binary_dilation(keep[labels],structure=np.ones((3,3)))&(b==0)
foreground |= (a!=b)&(b==0)
known=((b==8)|(b==15))&~ndimage.binary_dilation(foreground,iterations=2)
ys,xs=np.where(known);values=(b[known]==15).astype(int)

def fit(cx,cy):
    angle=(np.arctan2(ys-cy,xs-cx)+np.pi)/(2*np.pi)
    bins=np.minimum(2047,(angle*2048).astype(int))
    total=np.bincount(bins,minlength=2048)
    white=np.bincount(bins,weights=values,minlength=2048)
    return np.minimum(white,total-white).sum()

best=min((fit(cx,cy),cx,cy) for cx in range(220,341,6) for cy in range(180,361,6))
best=min((fit(cx,cy),cx,cy) for cx in np.arange(best[1]-6,best[1]+6.1,.5) for cy in np.arange(best[2]-6,best[2]+6.1,.5))
_,cx,cy=best
angle=np.arctan2(ys-cy,xs-cx);order=np.argsort(angle);angles=angle[order];v=b[known][order]
yy,xx=np.indices(b.shape);query=np.arctan2(yy-cy,xx-cx);right=np.searchsorted(angles,query).clip(1,len(angles)-1);left=right-1
nearest=np.where(abs(query-angles[left])<=abs(query-angles[right]),left,right)
recovered=v[nearest]
background=b.copy();erase=text_extent&~foreground;background[erase]=recovered[erase]
font=ImageFont.truetype('C:/work_han/font_graph/ext/나눔/NanumGothicBold.ttf',100)
text='대승리';bounds=font.getbbox(text);mask=Image.new('L',(bounds[2]-bounds[0],bounds[3]-bounds[1]));ImageDraw.Draw(mask).text((-bounds[0],-bounds[1]),text,font=font,fill=255)
mask=mask.resize((330,88),Image.Resampling.BILINEAR).point(lambda p:255 if p>=96 else 0)
full=Image.new('L',images[0].size);full.paste(mask,(11,14));outline=np.array(full.filter(ImageFilter.MaxFilter(5)))>0;letters=np.array(full)>0
work=w/'reverse/victory_localization';work.mkdir(parents=True,exist_ok=True)
Image.fromarray(foreground.astype(np.uint8)*255).save(work/'foreground_mask.png')
Image.fromarray(erase.astype(np.uint8)*255).save(work/'original_text_mask.png')
for n,original,source in zip(['END1_1','END1_2'],images,[a,b]):
    result=source.copy()
    ray=recovered if n=='END1_2' else np.where(recovered==8,15,8)
    result[erase]=ray[erase]
    result[outline]=0;result[letters]=3;result[foreground]=source[foreground]
    # Everything beyond the old/new text masks must be identical to the source.
    allowed=erase|outline
    assert np.array_equal(result[~allowed],source[~allowed])
    assert np.array_equal(result[foreground],source[foreground])
    out=original.copy();out.putdata(result.ravel());out.save(inputs/f'GENM1.NSX__{n}.kor.png')
    print(n,'foreground pixels preserved; background edits limited to text')
print('ray center',cx,cy,'fit error',best[0])
