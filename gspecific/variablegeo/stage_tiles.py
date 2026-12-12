"""Repack full ROUND stage PNGs into the original MP2 tile slots."""
from io import BytesIO
import struct
from PIL import Image


def repack_stage(stage, reference, mp2, atlas_pixels):
    count=struct.unpack_from('<H',mp2)[0]
    tiles=struct.unpack_from('<'+str((len(mp2)-2)//2)+'H',mp2,2)
    columns=80
    expected=(columns*16,len(tiles)//columns*16)
    if len(tiles)%columns or stage.size!=expected:
        raise ValueError(f'Stage size must be {expected}, got {stage.size}')
    rgb=stage.convert('RGBA')
    mapping={tuple(c)+(255,):i for i,c in reversed(list(enumerate(reference.palette)))}
    pixels=bytearray()
    width,height=stage.size
    reduced_rows=0
    for y in range(0,height,2):
        row=list(rgb.crop((0,y,width,y+1)).getdata())
        second=list(rgb.crop((0,y+1,width,y+2)).getdata())
        reduced_rows+=row!=second
        for x,(color,other) in enumerate(zip(row,second)):
            if color not in mapping or other not in mapping:
                raise ValueError(f'Non-palette/transparent stage pixel at {x},{y}: {color}')
            if color==other:
                pixels.append(mapping[color])
            else:
                # Thin saturated lettering against a white/pale scanline
                # must retain its ink, not become a muddy palette average.
                chroma=max(color[:3])-min(color[:3])
                other_chroma=max(other[:3])-min(other[:3])
                ink=None
                if chroma>=128 and other_chroma<=50 and min(other[:3])>=170:
                    ink=color
                elif other_chroma>=128 and chroma<=50 and min(color[:3])>=170:
                    ink=other
                if ink is not None:
                    pixels.append(mapping[ink])
                    continue
                # Average the two display scanlines, then map back to the
                # original hardware palette. No silent dropping of odd rows.
                average=tuple((a+b)/2 for a,b in zip(color[:3],other[:3]))
                pixels.append(min(range(len(reference.palette)),key=lambda i:sum((a-b)**2 for a,b in zip(average,reference.palette[i]))))
    # Compare RGB rather than indices: original palettes may contain duplicates.
    native=Image.frombytes('L',(width,height//2),bytes(pixels))
    assigned={}
    output=bytearray(atlas_pixels)
    for i,tile in enumerate(tiles):
        if tile>=count or tile>=reference.width//16*(reference.height//8):
            raise ValueError(f'Invalid MP2 tile {tile} at map cell {i}')
        x,y=(i%columns)*16,(i//columns)*8
        patch=native.crop((x,y,x+16,y+8)).tobytes()
        colors=bytes(v for p in patch for v in reference.palette[p])
        if tile in assigned and assigned[tile][0]!=colors:
            raise ValueError(f'Shared tile {tile}: conflicting stage cells {assigned[tile][1]} and {(x,y*2)}')
        assigned[tile]=(colors,(x,y*2))
        tx,ty=(tile%(reference.width//16))*16,(tile//(reference.width//16))*8
        for row in range(8):
            start=(ty+row)*reference.width+tx
            output[start:start+16]=patch[row*16:row*16+16]
    # Rebuild with unchanged MP2 and validate the complete edited stage.
    atlas=Image.frombytes('L',(reference.width,reference.height),bytes(output))
    for i,tile in enumerate(tiles):
        tx,ty=(tile%(reference.width//16))*16,(tile//(reference.width//16))*8
        patch=atlas.crop((tx,ty,tx+16,ty+8)).tobytes()
        assert bytes(v for p in patch for v in reference.palette[p])==assigned[tile][0]
    png=Image.frombytes('P',(reference.width,reference.height),bytes(output))
    png.putpalette([v for c in reference.palette for v in c])
    stream=BytesIO()
    png.save(stream,format='PNG')
    return bytes(output),stream.getvalue(),{'map_tiles':len(tiles),'unique_tiles':len(assigned),'normalized_stage_rgb_roundtrip':True,'paired_rows_reduced':reduced_rows,'vertical_reduction':'preserve saturated ink on pale background; otherwise pair average and nearest original palette','original_mp2_preserved':True}
