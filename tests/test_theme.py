"""Temi dell'app desktop (bot/theme.py): niente Qt, solo coerenza delle palette e del QSS."""
from bot import theme


def test_palette_complete_e_qss_risolto():
    keys = set(theme.PALETTES[theme.DEFAULT])
    for name, pal in theme.PALETTES.items():
        assert set(pal) == keys, name
        css = theme.stylesheet(name, "/tmp/freccia.svg")
        assert "$" not in css and pal["accent"] in css and "/tmp/freccia.svg" in css
        assert "down-arrow" not in theme.stylesheet(name)       # senza file: freccia di Qt


def test_tema_sconosciuto_usa_il_default():
    assert theme.palette("viola") == theme.PALETTES[theme.DEFAULT]
    assert theme.palette("chiaro")["text2"] in theme.arrow_svg("chiaro")
