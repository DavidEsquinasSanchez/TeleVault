"""Fachada del servicio Telegram: store + cloud_bot + sync (Fase 13).

Se mantiene para compatibilidad de imports; la lógica vive en los
módulos por dominio.
"""
try:
    from store import *
    from cloud_bot import *
    from sync import *
except ImportError:
    from backend.store import *
    from backend.cloud_bot import *
    from backend.sync import *

__all__ = [name for name in list(globals()) if not name.startswith("__")]
