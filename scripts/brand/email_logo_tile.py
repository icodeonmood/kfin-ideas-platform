"""Put the supplied email lock-up on its own paper tile (DEC-172, BLD-D058). Nothing is redrawn.

Mail apps drop SVG, so the email header shows a hosted PNG. The pack (1pc-logo-handoff) supplies the Balance Mark
lock-up as `email-logo-on-light@2x.png` and `email-logo-on-dark@2x.png`, both on a transparent ground. On paper the
light one reads, but a mail app that darkens the page without telling the email (Gmail) would sink its black 1 and
CLUB. So, as the Spark mark's ink PNG did (BLD-A170), the light-mode lock-up carries its own paper ground: this lays
the supplied PNG, unchanged, on OFFER's paper (#F3F3F1, the email's light page colour) at the same size. The dark-mode
file is used as supplied.

    services/worker/.venv/bin/python scripts/brand/email_logo_tile.py
"""

from pathlib import Path

from PIL import Image

BRAND = Path(__file__).resolve().parents[2] / "apps" / "web" / "public" / "brand"
SOURCE = BRAND / "email-logo-on-light@2x.png"  # supplied, 164 x 48, shown at 82 x 24
OUT = BRAND / "email-logo-on-paper@2x.png"
PAPER = (243, 243, 241, 255)  # #F3F3F1, OFFER's paper (DEC-101)


def main() -> None:
    logo = Image.open(SOURCE).convert("RGBA")
    tile = Image.new("RGBA", logo.size, PAPER)
    tile.alpha_composite(logo)
    tile.convert("RGB").save(OUT, optimize=True)
    print("wrote", OUT, tile.size)


if __name__ == "__main__":
    main()
