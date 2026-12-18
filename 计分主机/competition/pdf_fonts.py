"""Keep CID-keyed CFF glyphs visible in macOS Quick Look and Preview."""
from io import BytesIO


def embed_cid_fonts(document, pdf):
    from fontTools.ttLib import TTFont
    from pydyf import Stream

    for obj in pdf.objects:
        if not isinstance(obj, Stream) or obj.extra.get('Subtype') != '/OpenType':
            continue
        # WeasyPrint has already subset the font. Keep its CIDs, metrics and
        # ToUnicode map, but embed the CFF program without the OpenType wrapper.
        with TTFont(BytesIO(obj.stream[0]), lazy=True) as font:
            if 'CFF ' not in font or not hasattr(font['CFF '].cff.topDictIndex[0], 'ROS'):
                continue
            obj.stream = [font.reader['CFF ']]
            obj.extra['Subtype'] = '/CIDFontType0C'
