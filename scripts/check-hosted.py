"""Non-destructive checks of the public fictional demo (only sessions are written)."""
import argparse
import hashlib
import json
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--order', default='BULK-PROC-00001', help='Released order with a saved final report')
    args = parser.parse_args()
    base = args.base_url.rstrip('/')
    if urlsplit(base).scheme != 'https':
        parser.error('Use the HTTPS hosted demo URL')
    cookies = CookieJar()
    client = build_opener(HTTPCookieProcessor(cookies))

    def request(path, method='GET', body=None, csrf=False):
        headers = {'Content-Type': 'application/json'}
        if csrf:
            headers['X-CSRF-Token'] = next(c.value for c in cookies if c.name == 'steritrack_csrf')
        data = json.dumps(body).encode() if body is not None else None
        try:
            response = client.open(Request(base + path, data=data, headers=headers, method=method), timeout=45)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()

    assert request('/api/health')[0] == 200
    assert request('/api/missing-hosted-check')[0] == 404
    assert request('/assets/missing-hosted-check.js')[0] == 404
    status, headers, content = request('/workspace/hosted-check')
    assert status == 200 and 'text/html' in headers['Content-Type']
    assert request('/api/auth/me')[0] == 401
    status, headers, _ = request('/api/auth/login', 'POST', {'username': 'qa-viewer', 'password': 'SteriView!2026'})
    assert status == 200
    session = next(value.lower() for value in headers.get_all('Set-Cookie') if value.startswith('steritrack_session='))
    assert 'secure' in session and 'httponly' in session and 'samesite=lax' in session
    assert request('/api/auth/me')[0] == 200
    assert request('/api/admin/mlps')[0] == 200
    assert request('/api/transactions')[0] == 200
    assert request('/api/transactions', 'POST', {'operation': 'MOVE_LP', 'source_lp': 'LP-10001',
                   'destination_location': 'ROOM_3', 'reason': 'View-only permissions check'}, csrf=True)[0] == 403
    status, _, content = request('/api/process-orders?' + urlencode({'q': args.order, 'limit': 25}))
    assert status == 200
    orders = json.loads(content)
    order = next(item for item in orders['items'] if item['order_number'] == args.order)
    order_path = '/api/process-orders/' + order['id']
    assert request(order_path + '/start', 'POST', {}, csrf=True)[0] == 403, 'View-only role must not start orders'
    assert request('/api/auth/logout', 'POST', {})[0] == 403, 'Missing CSRF must be rejected'
    status, headers, source = request(order_path + '/edhr/download')
    assert status == 200
    checksum = hashlib.sha256(source).hexdigest()
    assert checksum == headers['X-Content-SHA256']
    status, headers, pdf = request(order_path + '/edhr/pdf')
    assert status == 200 and pdf.startswith(b'%PDF-') and 'application/pdf' in headers['Content-Type']
    assert headers['X-Source-JSON-SHA256'] == checksum
    assert request('/api/auth/logout', 'POST', {}, csrf=True)[0] == 204
    assert request('/api/auth/me')[0] == 401
    print(json.dumps({'status': 'passed', 'order': args.order, 'order_total': orders['total'],
                      'pdf_bytes': len(pdf), 'source_sha256': checksum,
                      'checks': ['health', 'SPA reload', 'API/asset 404', 'secure HttpOnly session',
                                 'master data read access', 'transaction permissions',
                                 'role enforcement', 'CSRF', 'JSON checksum', 'PDF export', 'logout']}, indent=2))


if __name__ == '__main__':
    main()
