"""La interfaz: ventana principal, pantalla de proceso, tema, widgets, ventanas y animaciones."""
try:
    from rawflow.ui import a_salvo
    a_salvo.pon()                                # antes que ninguna ventana (un fallo al dibujar no tumba el evento)
except ImportError:                              # (sin Qt, p. ej. en el Python de la IA local)
    pass
