"""Instrument a disposable native C mission source tree before building it."""
import argparse
import re
from pathlib import Path

STAGES = {
    'integration/bplib_tcp_cla.c': ['BPLib_TCPCLA_Receive', 'BPLib_TCPCLA_Send'],
    'bplib/bpa/bi/src/bplib_bi.c': ['BPLib_BI_RecvFullBundleIn'],
    'bplib/bpa/stor/src/bplib_stor.c': ['BPLib_STOR_StoreBundle', 'BPLib_STOR_FlushPendingUnlocked',
                                       'BPLib_STOR_EgressForID'],
    'bpnode/fsw/src/bpnode_demo.c': ['BPNode_DemoWire'],
}


def instrument(root):
    """Validate every function signature before adding a timing scope to each body."""
    header = Path(__file__).with_name('node_profile.c').read_text()
    edits = {}
    for relative, names in STAGES.items():
        path = root / relative
        source = path.read_text()
        if 'struct bp_profile_scope' in source:
            raise ValueError(f'already instrumented: {path}')
        if relative.endswith('bplib_tcp_cla.c') and 'BPLib_TCPCLA_TryReceive(' in source:
            names = [*names, 'BPLib_TCPCLA_TryReceive']
        for name in names:
            pattern = rf'(?m)^BPLib_Status_t\s+{name}\s*\([^;{{}}]*\)\s*\{{'
            hook = {
                'BPLib_BI_RecvFullBundleIn': 'bp_profile_bundle("ingress", BundleIn, Size, bp_timer.start);',
                'BPLib_TCPCLA_Send': 'bp_profile_bundle("egress", bundle, size, bp_timer.start);',
            }.get(name, '')
            source, count = re.subn(pattern, lambda m: m[0] +
                '\n    struct bp_profile_scope bp_timer __attribute__((cleanup(bp_profile_finish)))'
                ' = {__func__, bp_profile_now()};\n    ' + hook, source)
            if count != 1:
                raise ValueError(f'expected one definition of {name} in {path}')
        # Insert after the source's includes to preserve feature-test macro ordering.
        last = source.index('struct bp_profile_scope bp_timer')
        first_function = source.rfind('BPLib_Status_t ', 0, last)
        first_function = source.rfind('\n', 0, first_function)
        edits[path] = '#ifndef _POSIX_C_SOURCE\n#define _POSIX_C_SOURCE 200809L\n#endif\n' + source[:first_function] + '\n' + header + source[first_function:]
    for path, source in edits.items():
        path.write_text(source)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scratch_checkout', type=Path)
    instrument(parser.parse_args().scratch_checkout)
