import mysql.connector

def get_connection():
    return mysql.connector.connect(
        host="localhost",
        user="shadel",
        password="Shadel123!",   # la misma del ALTER USER
        database="sisarm",        # o sisarm_shadel si estás usando ese
        port=3306
    )
