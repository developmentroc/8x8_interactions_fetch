import pymysql
import logging
import os
import sys

import requests
import time
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

ACCESS_KEY=os.getenv("ACCESS_KEY")
SECRET=os.getenv("SECRET")
db_host = os.getenv("MYSQL_HOST")
db_user = os.getenv("USR_DB")
db_pass = os.getenv("PASS_DB")
db_db = os.getenv("MYSQL_DB")

# variables de logger
logger = logging.getLogger('interactions_error')
current_path = os.getcwd()
#print(current_path)
handler = logging.FileHandler("{}/interactions_error.log".format(current_path))
formatter = logging.Formatter(
    '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
handler.setFormatter(formatter)
logger.addHandler(handler)
logger.setLevel(logging.ERROR)
logger.setLevel(logging.INFO)


def fetch_8x8_interactions(access_key, secret):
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
    logger.info("AUTENTICACION COMPLETADA")
    # generacion de reporte
    report_id = generate_8x8_report(headers)
    # verificacion de creacion
    logger.info("GENERACION DE REPORTE INICIADA")
    attempts = 0
    while True:
        report_status = verify_report_status(report_id, headers)
        if(report_status == "DONE"):
            break

        attempts += 1
        time.sleep(4)
        if(attempts == 200):
            raise RuntimeError("Verification on report creation was not available job suspended")
    logger.info("OBTENCION DE DATOS INICIADA")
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

def generate_8x8_report(headers):
    """Segunda peticion donde generaremos el reporte conforme se solicito"""
    
    # Reporte tiene que ser cada 15 min del dia creo?
    current_date = datetime.today()
    current_date_plus_15 = current_date + timedelta(minutes=15)
    # Segunda Request
    url = 'https://api.8x8.com/analytics/cc/v7/historical-metrics'
    json_data = {
        "type": "detailed-reports-interaction-details",
        "metrics": [
            "creationTime",
            "destination",
            "direction",
            "dispositionAction",
            "externalTransactionData",
            "finishedTime",
            "interactionId",
            "interactionLabels",
            "interactionType",
            "ivrTreatmentDuration",
            "mediaType",
            "originalInteractionId",
            "originalTransactionId",
            "origination",
            "outboundPhoneCode",
            "outboundPhoneCodeId",
            "outboundPhoneCodeList",
            "outboundPhoneCodeListId",
            "outboundPhoneCodeText",
            "outboundPhoneShortCode",
            "participantAssignNumber",
            "participantBusyDuration",
            "participantHandlingDuration",
            "participantHandlingEndTime",
            "participantHold",
            "participantHoldDuration",
            "participantId",
            "participantLongestHoldDuration",
            "participantName",
            "participantOfferAction",
            "participantOfferActionTime",
            "participantOfferDuration",
            "participantOfferTime",
            "participantProcessingDuration",
            "participantType",
            "participantWrapUpDuration",
            "participantWrapUpEndTime",
            "queueId",
            "queueName",
            "queueTime",
            "queueWaitDuration",
            "recordId",
            "time",
            "transactionId",
            "warmTransfersCompleted",
            "wrapUpCode",
            "wrapUpCodeId",
            "wrapUpCodeText",
            "wrapUpShortCode"
        ],
        "searchQuery": [
        ],
        "granularity": "day",
        "title": "US-EU Sales-Orders-10-secondsIVR",
        "dateRange": {
            # yyyy-mm-dd
            #"start": f"{current_date.strftime('%Y-%m-%dT%H:%M:00Z')}", 
            #"end": f"{current_date_plus_15.strftime('%Y-%m-%dT%H:%M:00Z')}"
            "start": "2025-07-01T06:00:00Z", 
            "end":  "2025-07-01T22:00:00Z"
        }, # ultimo registrado 07 julio
        "timezone": "America/Los_Angeles",
        "intraDayTimeRange": {
            "start": "07:30:00",
            "end": "20:00:00"
        }
    }

    try:
        response = requests.post(url, json=json_data, headers=headers)
        response.raise_for_status()  # Raises for any 4xx or 5xx
        data = response.json()
        print("Report generated successfully!")
        return data['id']
    except requests.exceptions.RequestException as e:
        raise RuntimeError("Error during report generation request to 8x8: " + e)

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
    agents_interactions = []

    while True:
        try:
            url = "https://api.8x8.com/analytics/cc/v7/historical-metrics/" + str(report_id) + "/data?page=" + str(page) + "&size=" + str(size)
            response_report = requests.get(url, headers=headers)
            response_report.raise_for_status()  # Raise an exception for HTTP errors
            agents_interactions.extend(response_report.json())
            page += 1
            time.sleep(2)  # Wait for 5 seconds
        except requests.exceptions.RequestException as error:
            print(" [IGNORE-DETAIL] Error on fourth request to 8x8 page n=" + str(page) + "with error" + str(error))
            break

    # Obtener datos de base de datos
    agents_full_data = agents_interactions

    final_arr = []
    for agent in agents_full_data:
        # print(agent['items'])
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

        final_arr.append((agent['items'][15]['value'], #  outboundPhoneCode
                          agent['items'][11]['value'], # mediaType
                          agent['items'][38]['value'], # queueId
                          agent['items'][40]['value'], # queueTime
                          agent['items'][39]['value'], # queueName
                          agent['items'][7]['value'], # interactionId
                          agent['items'][12]['value'], # originalTransactionId
                          agent['items'][2]['value'], # destination
                          agent['items'][3]['value'], # direction
                          
                          agent['items'][9]['value'], # interactionType
                          ",".join(agent['items'][8]['value']), # interactionLabels
                            agent['items'][1]['value'], # creationTime
                            agent['items'][6]['value']['value'], # finishedTime
                            agent['items'][27]['value'][0] if type(agent['items'][27]) != None and len(agent['items'][27]['value']) > 0 else None, # participantId
                            agent['items'][14]['value'], # origination
                            agent['items'][0]['value'], # time

                            agent['items'][19]['value'], # outboundPhoneCodeText
                            agent['items'][16]['value'], # outboundPhoneCodeId
                            agent['items'][22]['value'], # participantBusyDuration
                            agent['items'][23]['value'], # participantHandlingDuration
                            agent['items'][34]['value'], # participantProcessingDuration
                            agent['items'][10]['value'], # ivrTreatmentDuration
                            agent['items'][28]['value'], # participantLongestHoldDuration
                            agent['items'][25]['value'], # participantHold
                            agent['items'][26]['value'], # participantHoldDuration

                            agent['items'][41]['value'], # queueWaitDuration
                            # agent['items'][]['value'], # campaign_name
                            agent['items'][42]['value'], # recordId
                            agent['items'][31]['value'][0] if type(agent['items'][31]) != None and len(agent['items'][31]['value']) > 0 else None, # participantOfferAction
                            agent['items'][4]['value'], # dispositionAction
                            agent['items'][5]['value'], # externalTransactionData
                            agent['items'][45]['value'][0] if type(agent['items'][45]) != None and len(agent['items'][45]['value']) > 0 else None, # wrapUpCode
                            agent['items'][47]['value'][0] if type(agent['items'][47]) != None and len(agent['items'][47]['value']) > 0 else None, # wrapUpCodeText
                            agent['items'][36]['value'], # participantWrapUpDuration
                            agent['items'][44]['value'], # warmTransfersCompleted
                            agent['items'][43]['value'], # transactionId
                            agent['items'][32]['value']['value'], # participantOfferDuration
                          ))
    return final_arr


def to_iso8601(dt):
    """Converts a datetime object to a string in the ISO 8601 format."""
    return dt.strftime("%Y-%m-%d %H:%M:%S")


# TODO FALTA AJUSTAR CONSULTAS
def insert_8x8_interactions(times_arr):
    try:
        conn = pymysql.connect(
            host=db_host,
            user=db_user,
            password=db_pass,
            database=db_db
        )
        cursor = conn.cursor()

        query = """INSERT INTO `8X8_times_noor` (outbound_phone_code, media_type, queue_id, queue_time, queue_name, interaction_id, orig_interaction_id,
        destination_original, interaction_direction, interaction_type, interaction_labels, create_timestamp, end_timestamp, agent_id,
        agent_name, accept_timestamp, phone_code_text, phone_code_id, busy_duration, handling_duration, total_time, ivr_treatment_time,
        max_hold_time, hold_count, total_hold_time, queue_wait_duration, record_id, offer_action, disposition_code, ext_trans_data,
        wrap_up_code, wrap_up_text, wrap_up_duration, warm_transfers_completed, transaction_id, offer_duration)
        VALUES (%s, %s,%s, %s,%s, %s,%s, %s,%s, %s, %s, %s,%s, %s,%s,%s, %s,%s, %s, %s, %s,%s, %s,%s, %s,%s, %s,%s, %s, %s, %s,%s, %s,%s, %s,%s)"""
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
        logger.info("OBTENCION DE LA DATA INICIADA")
        eight_by_eight_data  = fetch_8x8_interactions(access_key, secret)
        logger.info("INSERCION COMENZADA")
        insert_8x8_interactions(eight_by_eight_data)
        logger.info("INSERCION COMPLETADA")
            

    except Exception as e:
        logger.error(e)
        sys.exit()

main()