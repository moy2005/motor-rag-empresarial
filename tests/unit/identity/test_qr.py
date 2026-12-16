from motor_rag.identity.infrastructure.qr import qr_svg


def test_qr_is_inline_svg_without_fixed_size() -> None:
    svg = qr_svg("otpauth://totp/Docta:ana%40empresa.mx?secret=ABC&issuer=Docta")
    assert svg.startswith("<svg")
    assert "viewBox" in svg
    assert "width=" not in svg.split(">", 1)[0]
