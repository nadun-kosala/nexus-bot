import sys
import os
import shutil

def get_base_path():
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return base_path

def get_db_path():
    if sys.platform == 'win32':
        app_dir = os.path.join(os.environ.get('APPDATA', os.path.expanduser("~")), "Nexus")
    else:
        app_dir = os.path.join(os.path.expanduser("~"), ".nexus")
        
    os.makedirs(app_dir, exist_ok=True)
    persistent_db = os.path.join(app_dir, "chatbot_knowledge.db")
    
    if not os.path.exists(persistent_db):
        bundled_db = os.path.join(get_base_path(), "database", "chatbot_knowledge.db")
        if os.path.exists(bundled_db):
            shutil.copy2(bundled_db, persistent_db)
            
    return persistent_db
