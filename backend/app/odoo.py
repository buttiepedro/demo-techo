from urllib.parse import urlsplit

import requests
from flask import current_app


class ErrorOdoo(Exception):
    def __init__(self, mensaje, incierto=False):
        super().__init__(mensaje)
        self.incierto = incierto


class Odoo:
    def __init__(self):
        url = urlsplit(current_app.config.get('ODOO_URL', ''))
        key = current_app.config.get('ODOO_API_KEY', '')
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment or not key:
            raise ErrorOdoo('Falta configurar una URL HTTPS y una API key válida de Odoo en el backend.')
        # ODOO_URL puede ser el enlace a una pantalla del servidor.
        self.base = f'{url.scheme}://{url.netloc}'
        self.headers = {
            'Authorization': f'bearer {key}',
            'Content-Type': 'application/json',
            'User-Agent': 'TECHO-Microcreditos',
        }
        database = current_app.config.get('ODOO_DB')
        if database:
            self.headers['X-Odoo-Database'] = database

    def call(self, model, method, datos):
        try:
            res = requests.post(
                f'{self.base}/json/2/{model}/{method}', headers=self.headers, json=datos,
                timeout=(5, 25), allow_redirects=False,
            )
        except requests.RequestException as error:
            current_app.logger.warning('Odoo: fallo de conexión en %s/%s (%s)', model, method, type(error).__name__)
            raise ErrorOdoo('El sistema de Odoo no responde. Verificá su estado antes de reintentar.', incierto=True) from error
        if res.status_code != 200:
            current_app.logger.warning('Odoo: HTTP %s en %s/%s', res.status_code, model, method)
            mensaje = (
                'Odoo rechazó el acceso. Revisá la API key y los permisos de la integración.'
                if res.status_code in (401, 403) else
                'El sistema de Odoo presenta fallos o rechazó la operación. Revisá su configuración.'
            )
            raise ErrorOdoo(mensaje, incierto=res.status_code >= 500 or 300 <= res.status_code < 400)
        try:
            return res.json()
        except ValueError as error:
            raise ErrorOdoo('Odoo devolvió una respuesta inválida. Verificá la operación antes de reintentar.', incierto=True) from error

    def search_read(self, model, domain, fields, limit=50):
        filas = self.call(model, 'search_read', {
            'domain': domain, 'fields': fields, 'limit': limit, 'order': 'id',
        })
        if not isinstance(filas, list) or any(not isinstance(fila, dict) for fila in filas):
            raise ErrorOdoo('Odoo devolvió una lista inválida.', incierto=True)
        return filas

    def categorias_vivienda(self):
        categorias = self.search_read('product.category', [['complete_name', 'ilike', 'Vivienda de Emergencia']], ['complete_name'])
        ids = [
            fila['id'] for fila in categorias
            if isinstance(fila.get('complete_name'), str)
            and fila['complete_name'].strip() == 'Producto Terminado / Vivienda de Emergencia'
        ]
        if not ids:
            raise ErrorOdoo('No se encontró la categoría Producto Terminado / Vivienda de Emergencia en Odoo.')
        return ids

    def pdf(self, pedido_id):
        ruta = self.call('sale.order', 'get_portal_url', {
            'ids': [pedido_id], 'report_type': 'pdf', 'download': True,
        })
        if not isinstance(ruta, str) or not ruta.startswith(f'/my/orders/{pedido_id}?'):
            raise ErrorOdoo('Odoo no devolvió un enlace válido para el PDF.')
        try:
            # El enlace de portal incorpora su token; no se expone al navegador.
            res = requests.get(self.base + ruta, timeout=(5, 25), allow_redirects=False)
        except requests.RequestException as error:
            raise ErrorOdoo('El sistema de Odoo no pudo entregar el PDF.') from error
        if res.status_code != 200 or not res.content.startswith(b'%PDF-'):
            raise ErrorOdoo('El sistema de Odoo no pudo generar el PDF de la cotización.')
        return res.content
