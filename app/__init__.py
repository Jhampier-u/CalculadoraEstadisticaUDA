"""Capa de aplicación: presentación, API REST, servicios y repositorios.

Es una capa fina sobre el núcleo de cálculo. Ninguna aritmética estadística
vive aquí: valida, delega en ``core`` y serializa (RES-06).

La aplicación se construye con ``app.main.create_app``, y su configuración sale
exclusivamente de variables de entorno (``app.config``, ``.env.example``).
"""
