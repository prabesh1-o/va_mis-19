
{
    'name': 'Prime Shifting Customer Import',
    'version': '19.0.1.0.0',
    'summary': 'Import button on the task kanban: upload a file of emails and create tasks in the Open stage',
    'category': 'Project',
    'depends': [
        'project',
        'mis_device',
    ],
    'data': [
        'views/project_views.xml',
        'views/task_device_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'prime_shifting_import/static/src/js/task_kanban_import.js',
        ],
    },
    'license': 'LGPL-3',
    'installable': True,
    'application': False,
}
