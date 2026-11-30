for f in ['C:/AI-Router/tests/test_server.py','C:/AI-Router/tests/test_ui.py','C:/AI-Router/requirements.txt','C:/AI-Router/build_exe.bat']:
    print('=== ' + f)
    for i, line in enumerate(open(f, encoding='utf-8', errors='replace').read().splitlines(), 1):
        print(str(i) + ': ' + line)
