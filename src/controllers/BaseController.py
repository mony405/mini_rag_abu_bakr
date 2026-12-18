from src.helpers.config import get_settings
import os
import random
import string

class BaseController:
    def __init__(self):
        self.app_settings = get_settings()
        # stores the path to my src dir
        self.base_dir = os.path.dirname(os.path.dirname(__file__))
        # uploaded pdf or files
        self.file_dir = os.path.join(
            self.base_dir,
            "assets/files"
        )
        # Local database storage
        self.database_dir = os.path.join(
            self.base_dir,
            "assets/database"
        )
    # to prevent uploaded files from having identical filenames.
    def generate_random_string(self, length:int=32):
            return ''.join(random.choices(string.ascii_lowercase + string.digits, k=length))
        
    def get_database_path(self, db_name: str):
        
        database_path = os.path.join(
            self.database_dir, db_name
        )
        
        if not os.path.exists(database_path):
            os.makedirs(database_path)
            
        return database_path