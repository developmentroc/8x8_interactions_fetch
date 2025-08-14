import pymysql
import logging
import os
import sys

import requests
import time
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

db_host = os.getenv("MYSQL_HOST")
db_user = os.getenv("USR_DB")
db_pass = os.getenv("PASS_DB")
db_db = os.getenv("MYSQL_DB")
ACCESS_KEY=os.getenv("ACCESS_KEY")
SECRET=os.getenv("SECRET")

# variables de logger
logger = logging.getLogger('attendance_error')
current_path = os.getcwd()
#print(current_path)
handler = logging.FileHandler("{}/attendance_error.log".format(current_path))
formatter = logging.Formatter(
    '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
handler.setFormatter(formatter)
logger.addHandler(handler)
logger.setLevel(logging.ERROR)
logger.setLevel(logging.INFO)


def fetch_8x8_times(access_key, secret, init_date):
    """
    Request la cual sera la principal que llamara a las demas para obtener los datos de tiempos de 8x8
    """
    # autenticacion
    token = authenticate(access_key,secret)
    headers = {
        'accept': 'application/json;charset=UTF-8',
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + token
    }
    
    # generacion de reporte
    report_id = generate_8x8_report(init_date, headers)
    # verificacion de creacion
    attempts = 0
    while True:
        report_status = verify_report_status(report_id, headers)
        if(report_status == "DONE"):
            break

        attempts += 1
        time.sleep(3)
        if(attempts == 40):
            raise RuntimeError("Verification on report creation was not available job suspended")
    
    # obtencion de datos
    data = fetch_data_from_report(report_id, headers)
    return data
    

def authenticate(access_key, secret):
    """
    Primera peticion donde nos autenticaremos para obtener el token para las requests siguientes
    """
    # Primera Request
    url = "https://api.8x8.com/oauth/v2/token"
    data = {
        'grant_type': 'client_credentials'
    }
    auth = (access_key, secret)
    headers = {
        'Content-Type': 'application/x-www-form-urlencoded'
    }
    response = requests.post(url, data=data, auth=auth, headers=headers)
    if response.status_code == 200:
        auth_response = response.json()  # Assuming the response is in JSON format
        print("Authentication was successful!")
        return auth_response['access_token']
    else:
        raise Exception("Authentication failed with status code: " + str(response.status_code))

def generate_8x8_report(init_date,headers):
    """Segunda peticion donde generaremos el reporte conforme se solicito"""
    
    # Reporte tiene que ser cada 15 min del dia creo?
    current_date = datetime.today()
    current_date_plus_15 = current_date + timedelta(minutes=15)
    # Segunda Request
    url = 'https://api.8x8.com/analytics/cc/v7/historical-metrics'
    json_data = {
        "dateRange": {
            # yyyy-mm-dd
            #"start": f"{current_date.strftime('%Y-%m-%dT%H:%M:00Z')}", 
            #"end": f"{current_date_plus_15.strftime('%Y-%m-%dT%H:%M:00Z')}"
            "start": "{}T06:00:00Z".format(init_date), 
            "end":  "{}T22:00:00Z".format(init_date)
        }, # ultimo registrado 07 julio
        "groupBy": { "name": "agent" },
        "metrics": ["loggedInTime", "busyTime", "onBreakTime", "workingOfflineTime", "availableTime"],
        "granularity": "15m",
        "timezone": "America/Los_Angeles",
        "includeSubTotal": False,
        "includeGrandTotal": True,
        "title": "Agent Time on Status",
        "type": "agent-status-time-on-status"
    }

    try:
        response = requests.post(url, json=json_data, headers=headers)
        response.raise_for_status()  # Raises for any 4xx or 5xx
        data = response.json()
        print("Report generated successfully!")
        return data['id']
    except requests.exceptions.RequestException as e:
        raise RuntimeError("Error during report generation request to 8x8: " + e)

    # try:
    #     report_gen_response = requests.post(url, json=json_data, headers=headers)
    #     report_gen_response.raise_for_status()  # Raise an exception for HTTP errors
    # except requests.exceptions.RequestException as error:
    #     raise requests.exceptions.RequestException(f"Error on second request to 8x8 {error}")
        
    # if report_gen_response.status_code == 200:
    #     response_data = report_gen_response.json()
    #     print("Report generated successfully!")
    #     return {"report_id" : response_data['id'], "report_status" : response_data['status']}
    # else:
    #     requests.exceptions.RequestException(f"Error on second request to 8x8 status code {report_gen_response.status_code}")


def verify_report_status(report_id, headers):
    """
    Metodo el cual verifica el status del reporte recien generado
    """
    # Tercera Request
    url = "https://api.8x8.com/analytics/cc/v7/historical-metrics/" + str(report_id) + "/status"

    try:
        report_status_response = requests.get(url, headers=headers)
        report_status_response.raise_for_status()  # Raise an exception for HTTP errors
        report_status_data = report_status_response.json()
        return report_status_data['status']
    except requests.exceptions.RequestException as error:
        raise RuntimeError("Error on third request to 8x8" + error)


def fetch_data_from_report(report_id, headers):
    """
    En esta peticion obtenemos y juntamos todos los datos del reporte generado
    """
    # Cuarta Request 
    page = 0
    size = 100
    agents_times = []

    while True:
        try:
            url = "https://api.8x8.com/analytics/cc/v7/historical-metrics/" + str(report_id) + "/data?page=" + str(page) + "&size=" + str(size)
            response_report = requests.get(url, headers=headers)
            response_report.raise_for_status()  # Raise an exception for HTTP errors
            agents_times.extend(response_report.json())
            page += 1
            time.sleep(3)  # Wait for 5 seconds
        except requests.exceptions.RequestException as error:
            print(" [IGNORE-DETAIL] Error on fourth request to 8x8 page n=" + str(page) + "with error" + str(error))
            break

    # Obtener datos de base de datos
    agents_full_data = agents_times
    totals = agents_full_data.pop() if agents_full_data else None

    final_arr = []
    for agent in agents_full_data:
        #print(agent['items'])
        # inner_agent = {}
        # inner_agent['start_time'] = agent['items'][0]['value']
        # inner_agent['end_time'] = agent['items'][1]['value']
        # inner_agent['agent'] = agent['items'][2]['value']
        # inner_agent['agent_id'] = agent['items'][3]['value']
        # inner_agent['available_time'] = agent['items'][4]['value']
        # inner_agent['busy_time'] = agent['items'][5]['value']
        # inner_agent['logged_in_time'] =  agent['items'][6]['value']
        # inner_agent['on_break_time'] =  agent['items'][7]['value']
        # inner_agent['working_offline_time'] = agent['items'][8]['value']

        # final_arr.append(inner_agent)

        final_arr.append((agent['items'][0]['value'], agent['items'][1]['value'], agent['items'][2]['value'], agent['items'][3]['value'], agent['items'][4]['value'], 
                          agent['items'][5]['value'], agent['items'][6]['value'], agent['items'][7]['value'], agent['items'][8]['value']))

    #final_arr.append([
    #    'Totals',
    #    totals['items'][2]['value'] if totals != None else 0,
    #    totals['items'][3]['value'] if totals != None else 0,
    #    totals['items'][4]['value'] if totals != None else 0,
    #    totals['items'][5]['value'] if totals != None else 0,
    #    totals['items'][6]['value'] if totals != None else 0
    #])
    return final_arr


def to_iso8601(dt):
    """Converts a datetime object to a string in the ISO 8601 format."""
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def insert_8x8_times(times_arr):
    try:
        conn = pymysql.connect(
            host=db_host,
            user=db_user,
            password=db_pass,
            database=db_db
        )
        cursor = conn.cursor()

        query = "INSERT INTO `8X8_times_noor` (start_time, end_time, agent, agent_id, available_time, busy_time, logged_in_time, on_break_time, working_offline_time) VALUES (%s, %s,%s, %s,%s, %s,%s, %s,%s)"
        cursor.executemany(query, times_arr)

        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(e)
        logger.error(e)

def main():
    try:
        access_key = ACCESS_KEY
        secret = SECRET
        init_date = datetime(2025,6,5).date()
        end_date_month = datetime(2025,6,30).date()

        while True:
            if(init_date <= end_date_month):
                eight_by_eight_data  = fetch_8x8_times(access_key, secret, init_date)
                insert_8x8_times(eight_by_eight_data)
                logger.info("{}, INSERCION COMPLETADA".format(init_date))
                print("{}, INSERCION COMPLETADA".format(init_date))
                init_date = init_date + timedelta(days=1)
            else:
                break
            

    except Exception as e:
        logger.error(e)
        sys.exit()

main()
