"""El tema de Office y los tintes de color, como Excel (los usan la importación de XLSX y los estilos de tabla)."""

import colorsys

# Tema de Office 2013–2022: fondo 1, texto 1, fondo 2, texto 2, acentos 1 a 6, hipervínculo y visitado (sin «#»).
OFFICE_THEME: tuple[str, ...] = (
    "FFFFFF",
    "000000",
    "E7E6E6",
    "44546A",
    "4472C4",
    "ED7D31",
    "A5A5A5",
    "FFC000",
    "5B9BD5",
    "70AD47",
    "0563C1",
    "954F72",
)


def tint(hexv: str, amount: float) -> str:
    """Aclara (tinte > 0) u oscurece (tinte < 0) un color «RRGGBB» como Excel: sobre la luminosidad en HLS."""
    if not amount:
        return hexv
    r, g, b = (int(hexv[i : i + 2], 16) / 255 for i in (0, 2, 4))
    h, lum, s = colorsys.rgb_to_hls(r, g, b)
    lum = lum * (1 + amount) if amount < 0 else lum * (1 - amount) + amount
    r, g, b = colorsys.hls_to_rgb(h, min(1.0, max(0.0, lum)), s)
    return "".join(f"{round(x * 255):02X}" for x in (r, g, b))


def luminance(color: str) -> float:
    """Luminancia relativa (WCAG) de «#RRGGBB»."""

    def lin(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    n = int(color.lstrip("#"), 16)
    return 0.2126 * lin(n >> 16) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255)


def contrast(a: str, b: str) -> float:
    """Contraste WCAG entre dos colores «#RRGGBB» (de 1 a 21)."""
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
