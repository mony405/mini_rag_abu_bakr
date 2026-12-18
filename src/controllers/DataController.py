from .BaseController import BaseController
from .ProjectController import ProjectController
from fastapi import UploadFile
from src.models import ResponseSignal
import re
import os

class DataController(BaseController):
    def __init__(self):
        super().__init__()
        self.size_scale = 1048576 # 1024 × 1024 ,convert mb to bytes
        
    # check if the file type and size are allowed
    def validate_uploaded_file(self, file:UploadFile):
        print("FILE TYPE:", file.content_type)
        print("ALLOWED TYPES:", self.app_settings.FILE_ALLOWED_TYPES)
        
        if file.content_type not in self.app_settings.FILE_ALLOWED_TYPES:
            print("the uploaded file's type is not allowed")
            return False, ResponseSignal.FILE_TYPE_NOT_SUPPORTED.value
        
        if file.size is not None and file.size > self.app_settings.FILE_MAX_SIZE * self.size_scale:
            print("the file size is larger than the maximum allowed size")
            return False, ResponseSignal.FILE_SIZE_EXCEEDED.value
        
        return True, ResponseSignal.FILE_UPLOAD_SUCCESS.value
    
    def generate_unique_filepath(self, orig_file_name: str,project_id: str):
        random_key = self.generate_random_string()
        project_path = ProjectController().get_project_path(project_id)
        cleaned_file_name = self.get_clean_file_name(
            orig_file_name=orig_file_name
        )
        new_file_path = os.path.join(
            project_path,
            random_key + "_" + cleaned_file_name
        )
        
        while os.path.exists(new_file_path):
            random_key = self.generate_random_string()
            new_file_path = os.path.join(
                        project_path,
                        random_key + "_" + cleaned_file_name
                    )
        return new_file_path, random_key + "_" + cleaned_file_name
        
        
    # clean the recieved file name from user
    def get_clean_file_name(self,orig_file_name:str):
         # replace spaces with underscore
        cleaned_file_name = orig_file_name.replace(" ", "_")
        # remove any special characters, except underscore and .
        cleaned_file_name = re.sub(r'[^\w.]', '', cleaned_file_name.strip())

        return cleaned_file_name
        