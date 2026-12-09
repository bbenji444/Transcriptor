"""Backend del localizador de Oráculo (API FastAPI).

La organización sigue la arquitectura hexagonal del monitor de noticias: ``domain`` y
``application`` forman el núcleo; ``adapters`` y ``api`` lo
conectan con el mundo exterior.
"""
