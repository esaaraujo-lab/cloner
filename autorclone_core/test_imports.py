import sys
import traceback
mods = [
    'autorclone_core.config',
    'autorclone_core.state',
    'autorclone_core.manifest',
    'autorclone_core.gcloud',
    'autorclone_core.drive_api',
    'autorclone_core.sa_manager',
    'autorclone_core.rclone_builder',
]
for m in mods:
    try:
        __import__(m)
        print('OK', m)
    except Exception as e:
        print('FAIL', m, e)
        traceback.print_exc()
        sys.exit(1)
print('All modules imported successfully')
