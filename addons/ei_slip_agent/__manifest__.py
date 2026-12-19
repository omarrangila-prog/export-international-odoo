{
    'name': 'Export International - Payment slip agent',
    'version': '20.0.1.0.0',
    'category': 'Accounting',
    'summary': 'A payment slip sent on WhatsApp (or uploaded) is read, its customer and bank codes are proposed, duplicates are checked '
               'and an Online Feeding entry is prepared as a draft. A person checks it and presses Yes; nothing is posted by itself.',
    'author': 'Odoovations',
    'license': 'LGPL-3',
    'depends': ['ei_daybook', 'ei_assistant'],
    'data': [
        'security/ir.access.csv',
        'data/data.xml',
        'views/slip_views.xml',
    ],
    'installable': True,
}
