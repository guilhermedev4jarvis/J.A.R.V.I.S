"""Escala tipografia, espaçamentos e medidas fixas da interface sem reiniciar."""

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QLayout, QWidget


_LIMITE_PADRAO = 16777215


def _medida(valor: int, fator: float, limite: int | None = None) -> int:
    resultado = max(0, round(valor * fator))
    return min(resultado, limite) if limite is not None else resultado


def _escalar_layout(layout: QLayout, fator: float) -> None:
    if not hasattr(layout, "_jarvis_medidas_base"):
        margens = layout.contentsMargins()
        layout._jarvis_medidas_base = (margens.left(), margens.top(), margens.right(), margens.bottom(), layout.spacing())
    esquerda, topo, direita, baixo, espacamento = layout._jarvis_medidas_base
    layout.setContentsMargins(_medida(esquerda, fator), _medida(topo, fator),
                              _medida(direita, fator), _medida(baixo, fator))
    if espacamento >= 0:
        layout.setSpacing(_medida(espacamento, fator))


def _escalar_widget(widget: QWidget, fator: float) -> None:
    if not hasattr(widget, "_jarvis_tamanho_base"):
        widget._jarvis_tamanho_base = (QSize(widget.minimumSize()), QSize(widget.maximumSize()), widget.font())
    minimo, maximo, fonte = widget._jarvis_tamanho_base
    largura_max = maximo.width() if maximo.width() >= _LIMITE_PADRAO else _medida(maximo.width(), fator)
    altura_max = maximo.height() if maximo.height() >= _LIMITE_PADRAO else _medida(maximo.height(), fator)
    novo_minimo = QSize(_medida(minimo.width(), fator), _medida(minimo.height(), fator))
    novo_maximo = QSize(largura_max, altura_max)
    widget.setMinimumSize(novo_minimo)
    widget.setMaximumSize(novo_maximo)
    nova_fonte = fonte
    if fonte.pointSizeF() > 0:
        nova_fonte.setPointSizeF(max(1.0, fonte.pointSizeF() * fator))
    elif fonte.pixelSize() > 0:
        nova_fonte.setPixelSize(max(1, round(fonte.pixelSize() * fator)))
    widget.setFont(nova_fonte)
    layout = widget.layout()
    if layout is not None:
        _escalar_layout(layout, fator)
    for filho in widget.children():
        if isinstance(filho, QWidget):
            _escalar_widget(filho, fator)


def aplicar_escala(root: QWidget, escala: float) -> None:
    """Recalcula toda a árvore a partir das dimensões originais guardadas."""
    fator = max(0.75, min(1.5, float(escala)))
    _escalar_widget(root, fator)
