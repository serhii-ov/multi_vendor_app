from rest_framework import status


class VendorError(Exception):
    def __init__(
            self, 
            message, 
            code, 
            http_status=status.HTTP_400_BAD_REQUEST,
            ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
