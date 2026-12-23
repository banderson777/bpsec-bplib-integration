"""Disposable TLS identities for loopback CLA comparisons."""
import subprocess


def certificates(work, nodes=(11, 12)):
    """Issue disposable P-256 certificates bound to the two TCPCLv4 TLS node IDs."""
    def openssl(*params):
        """Run the system provider in a private directory."""
        subprocess.run(['openssl', *params], cwd=work, check=True, capture_output=True, timeout=10)

    key = ['-nodes', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256']
    openssl('req', '-new', '-x509', *key, '-days', '1', '-subj', '/CN=Lab CA',
            '-keyout', 'ca.key', '-out', 'ca.pem')
    for node in nodes:
        folder = work / str(node)
        (folder / 'ca.pem').write_bytes((work / 'ca.pem').read_bytes())
        openssl('req', '-new', *key, '-subj', f'/CN=Node{node}', '-keyout',
                f'{node}/peer.key', '-out', 'peer.csr')
        (work / 'extensions').write_text(
            'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n'
            'extendedKeyUsage=clientAuth,serverAuth,1.3.6.1.5.5.7.3.35\n'
            f'subjectAltName=otherName:1.3.6.1.5.5.7.8.11;IA5:ipn:{node}.0\n')
        openssl('x509', '-req', '-days', '1', '-in', 'peer.csr', '-CA', 'ca.pem',
                '-CAkey', 'ca.key', '-CAcreateserial', '-extfile', 'extensions',
                '-out', f'{node}/peer.pem')
