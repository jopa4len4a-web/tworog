import os
from PIL import Image, ImageDraw, ImageFont
from config import STATIC_DIR

def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def make():
    os.makedirs(STATIC_DIR, exist_ok=True)
    bg = (45, 45, 45)
    fg = (225, 225, 225)
    def canvas(name, size, title=None):
        im = Image.new("RGB", size, bg)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((12,12,size[0]-12,size[1]-12), radius=28,
                            outline=(105,105,105), width=3)
        if title:
            d.text((32,28), title, fill=fg, font=font(30))
        im.save(os.path.join(STATIC_DIR, name))
    canvas("logo.png", (512,512), "ТВОРОЖОК")
    canvas("profile_bg.png", (900,520), "ПРОФИЛЬ")
    for name, title in [
        ("icon_order.png","ORDER"),("icon_ban.png","BAN"),("icon_mute.png","MUTE"),
        ("icon_settings.png","SETTINGS"),("icon_stats.png","STATS"),
        ("status_buyer.png","BUYER"),("status_seller.png","SELLER"),
        ("status_big_buyer.png","BIG BUYER")
    ]:
        canvas(name, (256,256), title)

if __name__ == "__main__":
    make()
