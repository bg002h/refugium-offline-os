#!/usr/bin/env python3
"""Draw the panel images of the scratch folder.

Weston 13 shows only images in its panel and gives every launcher a 32 pixel square, with the
image centred in it. So each text is drawn as one strip and cut into 32 pixel tiles, one launcher
each, which stand side by side. Each tile carries the words as its Description text."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

SESSION = Path(__file__).resolve().parents[1] / 'image/session'
FONT = '/usr/share/fonts/TTF/DejaVuSans-Bold.ttf'
TILE = 32
# name: words, the two lines drawn, ink, paper
IMAGES = {
    'wipe': ('Wipe scratch folder', ('Wipe scratch', 'folder'), (255, 255, 255, 255), (96, 32, 32, 255)),
    'warning': ('No encrypted scratch folder: temporary files stay in ordinary memory until power-off. '
                'You can go on.',
                ('No encrypted scratch folder: temporary files stay', 'in ordinary memory until power-off. You can go on.'),
                (0, 0, 0, 255), (255, 191, 0, 255)),
}


def main():
    font = ImageFont.truetype(FONT, 11)
    for name, (words, lines, ink, paper) in IMAGES.items():
        assert ' '.join(lines) == words
        tiles = -(-int(max(font.getlength(line) for line in lines) + 3) // TILE)
        strip = Image.new('RGBA', (tiles * TILE, TILE), paper)
        for line, middle in zip(lines, (9, 23)):
            ImageDraw.Draw(strip).text((tiles * TILE // 2, middle), line, font=font, fill=ink, anchor='mm')
        note = PngImagePlugin.PngInfo()
        note.add_text('Description', words)
        for tile in range(tiles):
            strip.crop((tile * TILE, 0, (tile + 1) * TILE, TILE)).save(
                SESSION / f'scratch-{name}-{tile}.png', pnginfo=note)
        print(name, tiles)


if __name__ == '__main__':
    main()
