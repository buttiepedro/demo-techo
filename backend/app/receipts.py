from datetime import timezone
from io import BytesIO
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from app.collections import ComprobanteCobro


def numero_comprobante(cobro_id):
    return f'TECHO-{cobro_id:08d}'


def concepto_cuota(ref):
    return f'{"Anticipo" if ref.startswith("A-") else "Cuota"} {ref.split("-", 1)[-1]}'


def guardar_comprobante(cobro, credito, punitorios):
    principales = {i.cuota_id: i.monto_centavos for i in cobro.imputaciones}
    intereses = {i.cuota_id: i.monto_centavos for i in cobro.imputaciones_punitorio}
    conceptos = []
    for cuota in credito.cuotas:
        if cuota.id not in principales and cuota.id not in intereses:
            continue
        etiqueta = concepto_cuota(cuota.ref)
        if cobro.precancelacion is not None and cobro.precancelacion.cuota_id == cuota.id:
            etiqueta = f'Precancelación de {etiqueta.lower()}'
        conceptos.append({
            'cuotaId': cuota.id, 'ref': cuota.ref, 'concepto': etiqueta,
            'vencimiento': cuota.vencimiento.isoformat(),
            'totalCentavos': cuota.monto_centavos,
            'recibidoCentavos': principales.get(cuota.id, 0),
            'pagadoCentavos': cuota.pagado_centavos, 'saldoCentavos': cuota.saldo,
        })
        punitorio = punitorios.get(cuota.id)
        if punitorio and punitorio['generadoCentavos']:
            recibido = intereses.get(cuota.id, 0)
            conceptos.append({
                'cuotaId': cuota.id, 'ref': cuota.ref, 'concepto': f'Punitorios · {concepto_cuota(cuota.ref).lower()}',
                'vencimiento': cuota.vencimiento.isoformat(),
                'totalCentavos': punitorio['generadoCentavos'],
                'recibidoCentavos': recibido,
                'pagadoCentavos': punitorio['pagadoCentavos'] + recibido,
                'saldoCentavos': punitorio['saldoCentavos'] - recibido,
            })

    fecha = cobro.creado_at
    fecha = fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)
    venta = credito.venta_odoo
    cobro.comprobante = ComprobanteCobro(datos={
        'version': 1, 'numero': numero_comprobante(cobro.id),
        'cobroId': cobro.id, 'creditoId': credito.id, 'familia': credito.familia,
        'proyecto': venta.cotizacion.datos['vivienda'] if venta else f'Crédito #{credito.id}',
        'fecha': fecha.astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).isoformat(),
        'autor': cobro.autor_nombre, 'conceptos': conceptos,
        'totalConceptosCentavos': sum(c['totalCentavos'] for c in conceptos),
        'pagadoAcumuladoCentavos': sum(c['pagadoCentavos'] for c in conceptos),
        'adeudadoCentavos': sum(c['saldoCentavos'] for c in conceptos),
        'recibidoCentavos': cobro.total_centavos,
        'aplicadoCentavos': cobro.total_centavos - cobro.saldo_favor_centavos,
        'saldoFavorCentavos': cobro.saldo_favor_centavos,
        'medios': [{'medio': m.medio, 'montoCentavos': m.monto_centavos} for m in cobro.medios],
    })


def dinero(centavos):
    entero, fraccion = divmod(centavos, 100)
    return f'$ {entero:,}'.replace(',', '.') + f',{fraccion:02d}'


def renderizar_pdf(datos):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    salida = BytesIO()
    documento = SimpleDocTemplate(
        salida, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36,
        title=f'Comprobante de pago {datos["numero"]}', author='TECHO', invariant=1,
    )
    estilos = getSampleStyleSheet()
    texto = ParagraphStyle('recibo', parent=estilos['Normal'], fontSize=9, leading=13)
    derecha = ParagraphStyle('importe', parent=texto, alignment=TA_RIGHT)
    blanco = ParagraphStyle('cabecera', parent=texto, textColor=colors.white, fontSize=12, leading=17)
    azul = colors.HexColor('#1e2f6b')
    gris = colors.HexColor('#e2e8f0')
    ancho = A4[0] - 72

    def parrafo(valor, estilo=texto):
        return Paragraph(escape(str(valor)), estilo)

    encabezado = Table([[
        parrafo('TECHO · Comprobante de pago', blanco),
        parrafo(datos['numero'], blanco),
    ]], colWidths=[ancho * 0.63, ancho * 0.37])
    encabezado.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), azul),
        ('TOPPADDING', (0, 0), (-1, -1), 12),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 12),
    ]))
    fecha, hora = datos['fecha'].split('T')
    anio, mes, dia = fecha.split('-')
    contenido = [
        encabezado, Spacer(1, 16),
        parrafo(f'Cliente / familia: {datos["familia"]}'),
        parrafo(f'Proyecto / vivienda: {datos["proyecto"]}'),
        parrafo(f'Crédito #{datos["creditoId"]} · Cobro #{datos["cobroId"]}'),
        parrafo(f'Fecha de pago: {dia}/{mes}/{anio} {hora[:5]} (Argentina)'),
        Spacer(1, 16),
    ]
    if datos['conceptos']:
        filas = [[parrafo(c) for c in ['Concepto', 'Monto total', 'Este pago', 'Pagado acumulado', 'Adeudado']]]
        for concepto in datos['conceptos']:
            filas.append([
                parrafo(f'{concepto["concepto"]} · vence {concepto["vencimiento"]}'),
                *[parrafo(dinero(concepto[campo]), derecha) for campo in (
                    'totalCentavos', 'recibidoCentavos', 'pagadoCentavos', 'saldoCentavos',
                )],
            ])
        tabla = Table(filas, colWidths=[ancho * 0.32] + [ancho * 0.17] * 4, repeatRows=1, hAlign='LEFT')
        tabla.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LINEBELOW', (0, 0), (-1, -1), 0.4, gris),
            ('TOPPADDING', (0, 0), (-1, -1), 9),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 9),
        ]))
        contenido.append(tabla)
    else:
        contenido.append(parrafo('Entrega a cuenta sin imputación a cuotas: el importe quedó como saldo a favor.'))

    resumen = []
    if datos['conceptos']:
        resumen.extend([
            ('Monto total de conceptos incluidos', datos['totalConceptosCentavos']),
            ('Pagado acumulado (incluye pagos anteriores)', datos['pagadoAcumuladoCentavos']),
        ])
    resumen.append(('Dinero entregado en este pago', datos['recibidoCentavos']))
    if datos['conceptos']:
        resumen.append(('Total adeudado de los conceptos incluidos', datos['adeudadoCentavos']))
    if datos['saldoFavorCentavos']:
        resumen.append(('Saldo a favor generado por este pago', datos['saldoFavorCentavos']))
    totales = Table(
        [[parrafo(etiqueta), parrafo(dinero(importe), derecha)] for etiqueta, importe in resumen],
        colWidths=[ancho * 0.7, ancho * 0.3],
    )
    totales.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    medios = {'efectivo': 'Efectivo', 'transferencia': 'Transferencia', 'deposito': 'Depósito', 'mercadopago': 'Mercado Pago'}
    contenido.extend([Spacer(1, 12), totales, Spacer(1, 12)])
    for medio in datos['medios']:
        contenido.append(parrafo(f'{medios[medio["medio"]]}: {dinero(medio["montoCentavos"])}'))
    contenido.extend([
        Spacer(1, 12), parrafo(f'Registrado por: {datos["autor"]}'),
        Spacer(1, 16), parrafo('Comprobante no fiscal generado por la app. No reemplaza una factura.'),
        parrafo('Importes y saldos al momento del pago. El adeudado corresponde solo a los conceptos incluidos, no al saldo total del crédito.'),
    ])
    documento.build(contenido)
    return salida.getvalue()
