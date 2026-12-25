"""Static catalog of trusted, bundled implementations. Merely listing grants nothing."""
from dieshi_core.extensions import Registry
from dieshi_plugins.address import ADDRESS
from dieshi_plugins.library import LIBRARY
from dieshi_plugins.official import HEARTWAVE
from dieshi_plugins.semantic import SEMANTIC

BUNDLED = (ADDRESS, *LIBRARY, SEMANTIC, HEARTWAVE)


def catalog():
    return Registry(owner="catalog", scope="private", approved=BUNDLED).catalog()


if __name__=="__main__":
    import json
    print(json.dumps(catalog(), ensure_ascii=False, indent=2))
