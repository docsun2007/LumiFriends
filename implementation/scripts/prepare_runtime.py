"""Derive soft local motion from the unchanged handoff images."""
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

PROJECT = Path(__file__).resolve().parents[1]
HANDOFF = PROJECT.parent
OUT = PROJECT / 'runtime_art'
SIZE = 384

# Normalized control points, measured on the supplied 768 px idle canvases.
POINTS = {
    'penguin': ((.56, .25), (.39, .62), (.23, .53)),
    'otter': ((.53, .28), (.56, .50), (.35, .81)),
    'dragon': ((.61, .32), (.35, .50), (.38, .79)),
    'lumi': ((.60, .35), (.45, .29), (.36, .76)),
}


def warp(image, points, t, family):
    face, limb, loose = points
    if family == 'idle':
        offsets = [(*face, .26, .005*t, -.011*t), (*limb, .23, -.007*t, -.009*t),
                   (*loose, .20, 0, .011*t)]
    elif family == 'gesture':
        offsets = [(*face, .24, .018*t, -.032*t), (*limb, .17, .021*t, -.067*t),
                   (*loose, .16, -.030*t, .025*t)]
    elif family == 'look':
        offsets = [(*face, .16, .037*t, -.014*abs(t)), (*limb, .19, .006*t, 0)]
    else:
        offsets = [(*loose, .17, -.053*t, -.024*t), (*limb, .21, -.021*t, -.008*t)]

    def sample(x, y):
        u, v = x / SIZE, y / SIZE
        dx, dy = 0., 0.
        for cx, cy, r, tx, ty in offsets:
            falloff = math.exp(-((u-cx)**2+(v-cy)**2) / r**2)
            dx += tx * falloff
            dy += ty * falloff
        anchor = min(1., max(0., (.90-v) / .12))
        return x - dx*SIZE*anchor, y - dy*SIZE*anchor

    mesh = []
    for y in range(0, SIZE, 24):
        for x in range(0, SIZE, 24):
            corners = ((x,y), (x,y+24), (x+24,y+24), (x+24,y))
            mesh.append(((x,y,x+24,y+24), tuple(k for pt in corners for k in sample(*pt))))
    return image.transform(image.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)


# Source-relative bounds around the cup for each otter drawing.
OTTER_CUP = {
    'idle':(.548,.414,.664,.548), 'blink':(.541,.414,.660,.548),
    'drag':(.506,.285,.622,.411), 'sleep':(.704,.739,.827,.856),
    'read':(.677,.742,.792,.860), 'walk':(.679,.417,.813,.550),
    '00':(.597,.420,.720,.551), '01':(.613,.423,.740,.553),
    '02':(.585,.424,.717,.556), '03':(.592,.420,.720,.551),
    '04':(.590,.420,.713,.550), '05':(.611,.425,.735,.556),
    '06':(.593,.424,.722,.555), '07':(.600,.420,.724,.550),
}


def without_cup(image, pose):
    x0,y0,x1,y1 = (round(v*SIZE) for v in OTTER_CUP[pose])
    mask = Image.new('L',image.size)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((x0-2,y0-2,x1+2,y1+2),radius=8,fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(2))
    if pose in ('sleep','read'):
        return Image.composite(Image.new('RGBA',image.size),image,mask)
    # Recover texture from the nearby shoulder, and shape it into the clasped paw.
    patch = Image.new('RGBA',image.size)
    sample = image.crop((x0-64,y0+15,x0-28,y0+46))
    fur = ImageOps.colorize(ImageOps.grayscale(sample),'#503726','#cfaa80').convert('RGBA')
    fur = fur.resize((x1-x0+10,y1-y0+10),Image.Resampling.BICUBIC)
    alpha = Image.new('L',fur.size)
    painter = ImageDraw.Draw(alpha)
    painter.ellipse((1,2,fur.width-3,fur.height-3),fill=255)
    fur.putalpha(alpha.filter(ImageFilter.GaussianBlur(1.2)))
    patch.paste(fur,(x0-5,y0-5))
    return Image.composite(patch,image,mask)


def scarf_color(image, role, pose, color):
    source = image.load()
    new = image.copy()
    target = new.load()
    if role == 'penguin':
        top,bottom = (.46,.80) if pose == 'sleep' else (.34,.685) if pose != 'drag' else (.29,.635)
        def match(r,g,b):
            return min(1,max(0,(r-b-23)/37)) * min(1,max(0,(g-b-17)/38))
    else:
        top,bottom = (.41,.68) if pose == 'sleep' else (.414,.657) if pose != 'drag' else (.335,.65)
        def match(r,g,b):
            return min(1,max(0,(b-r-7)/20)) * min(1,max(0,(g-r-5)/18))
    tint = (206,107,126) if color == 'berry' else (94,156,132)
    for y in range(round(SIZE*top),round(SIZE*bottom)):
        for x in range(round(SIZE*.12),round(SIZE*.84)):
            r,g,b,a = source[x,y]
            strength = match(r,g,b)
            if a and strength:
                luminance = (.25*r+.60*g+.15*b)/167
                target[x,y] = tuple(round(old*(1-strength)+min(255,new*luminance)*strength)
                                    for old,new in zip((r,g,b),tint)) + (a,)
    return new


def extra_reference(role, target):
    box = {'penguin':(.513,.302,.663,.488), 'otter':(.832,.303,.997,.488)}[role]
    board = Image.open(HANDOFF/'assets/reference/original_character_board.png').convert('RGB')
    region = board.crop(tuple(round(v*board.size[i%2]) for i,v in enumerate(box)))
    mask = Image.new('L',region.size)
    draw = ImageDraw.Draw(mask)
    bg = (249,240,226)
    region_px = region.load()
    for y in range(region.height):
        for x in range(region.width):
            r,g,b = region_px[x,y]
            difference = sum(abs(a-c) for a,c in zip((r,g,b),bg))
            if difference > 49:
                draw.point((x,y),fill=255)
    width,height = mask.size
    pixels = mask.load()
    seen = bytearray(width*height)
    largest = []
    for y in range(height):
        for x in range(width):
            at = y*width+x
            if not pixels[x,y] or seen[at]:
                continue
            queue = [(x,y)]
            seen[at] = 1
            for u,v in queue:
                for a,b in ((u+1,v),(u-1,v),(u,v+1),(u,v-1)):
                    if 0<=a<width and 0<=b<height and pixels[a,b] and not seen[b*width+a]:
                        seen[b*width+a] = 1
                        queue.append((a,b))
            if len(queue) > len(largest):
                largest = queue
    mask = Image.new('L',region.size)
    ImageDraw.Draw(mask).point(largest,fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(.62))
    region.putalpha(mask)
    bounds = mask.getbbox()
    if bounds is None:
        raise ValueError(f'Missing secondary pose: {role}')
    region = region.crop(bounds)
    region.thumbnail((290,200),Image.Resampling.LANCZOS)
    canvas = Image.new('RGBA',(SIZE,SIZE))
    canvas.alpha_composite(region,((SIZE-region.width)//2,343-region.height))
    canvas.save(target/'board_recline.png')


def main():
    manifest = json.loads((HANDOFF/'config'/'character_manifest.json').read_text(encoding='utf-8'))
    for role in manifest['characters']:
        name = role['id']
        directory = OUT/name
        directory.mkdir(parents=True, exist_ok=True)
        if name in ('penguin','otter'):
            extra_reference(name,directory)
        paths = {pose: HANDOFF/info['file'] for pose,info in role['poses'].items()}
        paths.update({Path(info['file']).stem: HANDOFF/info['file'] for info in role['walk']['frames']})
        idle = Image.open(paths['idle']).convert('RGBA').resize((SIZE,SIZE),Image.Resampling.LANCZOS)
        outfits = ('berry','pine') if name in ('penguin','lumi') else ('nocup',) if name == 'otter' else ()
        for costume in ('',*outfits):
            target = directory/costume
            target.mkdir(exist_ok=True)
            if costume:
                alter = (lambda im,pose: without_cup(im,pose)) if costume == 'nocup' else (
                    lambda im,pose: scarf_color(im,name,pose,costume))
                for pose,path in paths.items():
                    image = Image.open(path).convert('RGBA').resize((SIZE,SIZE),Image.Resampling.LANCZOS)
                    alter(image,pose).save(target/f'{pose}.png')
            center = idle if not costume else alter(idle,'idle')
            if name == 'dragon':
                book = Image.open(paths['read']).convert('RGBA').resize((SIZE,SIZE),Image.Resampling.LANCZOS)
                for n in range(9):
                    warp(book,((.58,.35),(.31,.49),(.32,.46)),n/8,'wind').save(target/f'readwing{n}.png')
            for family, count in (('idle',7),('gesture',9),('look',9),('wind',9)):
                for n in range(count):
                    warp(center, POINTS[name], 2*n/(count-1)-1, family).save(target/f'{family}{n}.png')
    print('Generated local motion sprites for four characters')


if __name__ == '__main__':
    main()
