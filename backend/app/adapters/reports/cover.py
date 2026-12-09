"""La red de nodos de la portada del PDF, como la del reporte del monitor.

Adaptado de ``network_svg`` (``adapters/reports/oraculo.py`` del monitor,
``monitor-noticias@a745797``): la misma red cian de las portadas de Oráculo,
con una semilla fija por reporte (el expediente). Se agregan unos nodos
esmeralda, el segundo color del HUD del localizador. El resto del
``oraculo.py`` del monitor es de noticias y no se copió.

No hace: no lleva texto (solo números del dibujo).
"""

import math
import random

NETWORK_NODES = 46
NETWORK_LINK_DISTANCE = 150
NETWORK_WIDTH = 800
NETWORK_HEIGHT = 520
# Uno de cada tantos nodos va en esmeralda (el resto en cian).
EMERALD_EVERY = 5
_CYAN = "#00d2ff"
_EMERALD = "#34d399"
_MIN_NODE_RADIUS = 1.2
_MAX_NODE_RADIUS = 3.6
_MAX_LINK_OPACITY = 0.55


def network_svg(seed: str) -> str:
    """La red de nodos de la portada.

    El mismo reporte siempre dibuja la misma red, y no hace falta ninguna
    imagen externa.

    Args:
        seed: Semilla (el número de expediente).

    Returns:
        Un ``<svg>`` con nodos y conexiones sobre transparente.
    """
    rng = random.Random(seed)  # noqa: S311 — dibujo decorativo, no criptografía
    nodes = [
        (
            rng.uniform(0, NETWORK_WIDTH),
            rng.uniform(0, NETWORK_HEIGHT),
            rng.uniform(_MIN_NODE_RADIUS, _MAX_NODE_RADIUS),
        )
        for _ in range(NETWORK_NODES)
    ]
    lines = []
    for i, (x1, y1, _) in enumerate(nodes):
        for x2, y2, _ in nodes[i + 1 :]:
            distance = math.hypot(x2 - x1, y2 - y1)
            if distance < NETWORK_LINK_DISTANCE:
                opacity = _MAX_LINK_OPACITY * (1 - distance / NETWORK_LINK_DISTANCE)
                lines.append(
                    f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                    f'stroke="{_CYAN}" stroke-opacity="{opacity:.2f}" stroke-width="0.8"/>'
                )
    dots = [
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" '
        f'fill="{_EMERALD if index % EMERALD_EVERY == 0 else _CYAN}" fill-opacity="0.85"/>'
        for index, (x, y, r) in enumerate(nodes)
    ]
    view_box = f"0 0 {NETWORK_WIDTH} {NETWORK_HEIGHT}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}" class="network" '
        f'preserveAspectRatio="xMidYMid slice">{"".join(lines)}{"".join(dots)}</svg>'
    )
