"""Resize only the disposable native mission made by build_secure.sh."""
import os
from pathlib import Path


def resize(path, old, new, count=1):
    """Fail on source drift rather than building a partly resized mission."""
    path = Path(path)
    source = path.read_text()
    if source.count(old) != count:
        raise RuntimeError(f"review {path} for the large-segment build")
    path.write_text(source.replace(old, new))


if __name__ == "__main__":
    if Path.cwd() != Path(os.environ["OUT"]).resolve() / "src" or Path(".git").exists():
        raise RuntimeError("use the disposable build_secure.sh tree")
    cfg = "bplib/inc/bplib_cfg.h"
    resize(cfg, "BPLIB_MAX_BUNDLE_LEN                    17000",
           "BPLIB_MAX_BUNDLE_LEN                    1052672")
    resize(cfg, "BPLIB_MAX_PAYLOAD_SIZE                  16384",
           "BPLIB_MAX_PAYLOAD_SIZE                  1048616")
    resize("bpnode/config/default_bpnode_platform_cfg.h", "16000000u", "134217728u")
    for field, count in (("data", 1), ("previous", 1), ("payload", 2)):
        resize("bpnode/fsw/src/bpnode_demo.c", f"uint8_t {field}[8192]",
               f"uint8_t {field}[BPLIB_MAX_PAYLOAD_SIZE]", count)
    resize("demo/five_node.py", "262144", "8388608", 3)
    resize("demo/five_node.py", "#undef BPNODE_CLA_IN_STACK_SIZE",
           """#undef BPNODE_ADU_IN_STACK_SIZE
#undef BPNODE_ADU_OUT_STACK_SIZE
#undef BPNODE_GEN_WRKR_STACK_SIZE
#define BPNODE_ADU_IN_STACK_SIZE 8388608
#define BPNODE_ADU_OUT_STACK_SIZE 8388608
#define BPNODE_GEN_WRKR_STACK_SIZE 8388608
#undef BPNODE_CLA_IN_STACK_SIZE""")
    resize("bpnode/fsw/src/bpnode_demo.c", "workers[i], 0, 32768,", "workers[i], 0, 8388608,")
