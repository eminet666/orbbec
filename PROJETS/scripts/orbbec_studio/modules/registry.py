"""Liste unique des onglets, dans l'ordre d'affichage.
Ajouter / retirer / masquer un onglet = une ligne ici (commenter pour masquer).
Les titres des modules commencent par leur numéro (« 3. ... ») : le bandeau d'étapes s'en sert."""
from .bag_module import BagModule
from .cloud_module import CloudModule
from .extract_module import ExtractModule
from .guides_module import GuidesModule
from .rig_module import RigModule

MODULES = [
    GuidesModule,       # 0
    BagModule,          # 1
    ExtractModule,      # 2
    RigModule,          # 3  (pipeline Data -> Rig)
    CloudModule,        # 4  (nuages de points, hors pipeline)
]
START_TAB = BagModule   # onglet actif au démarrage
