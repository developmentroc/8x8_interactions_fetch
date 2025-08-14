import pymysql
from contextlib import closing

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


NUM_COLS = 36  # must match your INSERT column count
INSERT_SQL = """INSERT INTO `interactions_8x8` (outbound_phone_code, media_type, queue_id, queue_time, queue_name,interaction_id, orig_interaction_id, destination_original, interaction_direction,interaction_type, interaction_labels, create_timestamp, end_timestamp, agent_id,agent_name, accept_timestamp, phone_code_text, phone_code_id, busy_duration,handling_duration, total_time, ivr_treatment_time, max_hold_time, hold_count,total_hold_time, queue_wait_duration, record_id, offer_action, disposition_code,ext_trans_data, wrap_up_code, wrap_up_text, wrap_up_duration,warm_transfers_completed, transaction_id, offer_duration) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s);"""


def fetch_8x8_interactions(access_key, secret, init_date):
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
    report_id = generate_8x8_report(init_date, headers)
    # verificacion de creacion
    logger.info("GENERACION DE REPORTE INICIADA")
    attempts = 0
    while True:
        report_status = verify_report_status(report_id, headers)
        if(report_status == "DONE"):
            break

        attempts += 1
        time.sleep(3)
        if(attempts == 40):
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

def generate_8x8_report(init_date, headers):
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
            "start": "{}T06:00:00Z".format(init_date), 
            "end":  "{}T22:00:00Z".format(init_date) # 22:00:00Z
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
        # final_arr.append(inner_agent)
        labels_val = g(agent, 8, 'value', default=[])
        interaction_labels = ",".join(labels_val) if isinstance(labels_val, list) else labels_val


        final_arr.append((
            g(agent, 15, 'value'),  # outboundPhoneCode
            g(agent, 11, 'value'),  # mediaType
            g(agent, 38, 'value'),  # queueId
            g(agent, 40, 'value'),  # queueTime
            g(agent, 39, 'value'),  # queueName
            g(agent, 7,  'value'),  # interactionId
            g(agent, 12, 'value'),  # originalTransactionId
            g(agent, 2,  'value'),  # destination
            g(agent, 3,  'value'),  # direction
            g(agent, 9,  'value'),  # interactionType
            interaction_labels,     # interactionLabels
            g(agent, 1,  'value'),  # creationTime
            g(agent, 6,  'value', 'value'),  # finishedTime
            first(g(agent, 27, 'value', default=None)),  # participantId
            g(agent, 14, 'value'),  # origination
            g(agent, 0,  'value'),  # time
            g(agent, 19, 'value'),  # outboundPhoneCodeText
            g(agent, 16, 'value'),  # outboundPhoneCodeId
            g(agent, 22, ('value','value')),  # participantBusyDuration
            g(agent, 23, ('value','value')),  # participantHandlingDuration
            g(agent, 34, ('value','value')),  # participantProcessingDuration
            g(agent, 10, ('value','value')),  # ivrTreatmentDuration
            g(agent, 28, ('value','value')),  # participantLongestHoldDuration
            g(agent, 25, 'value'),  # participantHold
            g(agent, 26, ('value','value')),  # participantHoldDuration
            g(agent, 41, ('value','value')),  # queueWaitDuration
            g(agent, 42, 'value'),  # recordId
            first(g(agent, 31, 'value', default=None)),  # participantOfferAction
            g(agent, 4,  'value'),  # dispositionAction
            g(agent, 5,  'value'),  # externalTransactionData
            first(g(agent, 45, 'value', default=None)),  # wrapUpCode
            first(g(agent, 47, 'value', default=None)),  # wrapUpCodeText
            g(agent, 36, ('value','value')),  # participantWrapUpDuration
            g(agent, 44, 'value'),  # warmTransfersCompleted
            g(agent, 43, 'value'),  # transactionId
            g(agent, 32, 'value', 'value'),  # participantOfferDuration
        ))
    return final_arr

def g(agent, idx, *path, default=None):
    """Safely get agent['items'][idx][path...], or default if anything is missing/wrong."""
    try:
        v = agent['items'][idx]
        for k in path:
            v = v[k]
        return v
    except (KeyError, IndexError, TypeError):
        return default

def first(x, default=None):
    """Return x[0] if x is a sequence with at least one item; else default."""
    try:
        return x[0]
    except (TypeError, IndexError):
        return default



def to_iso8601(dt):
    """Converts a datetime object to a string in the ISO 8601 format."""
    return dt.strftime("%Y-%m-%d %H:%M:%S")


# TODO FALTA AJUSTAR CONSULTAS
def insert_8x8_interactions(times_arr, batch_size=200):
    """
    Inserts each tuple in times_arr individually, with robust validation and logging.
    Returns a summary dict with counts and failed rows.
    """
    summary = {
        "attempted": len(times_arr),
        "inserted": 0,
        "skipped_bad_length": 0,
        "failed": 0,
        "failed_rows": []  # list of (index, row, error_str)
    }

    try:
        conn = pymysql.connect(
            host=db_host,
            user=db_user,
            password=db_pass,
            database=db_db,
            autocommit=False  # we'll commit in batches
        )
        with closing(conn), closing(conn.cursor()) as cursor:
            batch_inserts = 0

            for i, row in enumerate(times_arr):
                # 1) Validate tuple size
                if not isinstance(row, (list, tuple)) or len(row) != NUM_COLS:
                    summary["skipped_bad_length"] += 1
                    err_msg = f"Row {i}: expected {NUM_COLS} values, got {len(row) if isinstance(row,(list,tuple)) else 'non-sequence'}"
                    logger.error(err_msg)
                    summary["failed_rows"].append((i, row, err_msg))
                    continue

                # 2) Try insert row-by-row to pinpoint failures
                try:
                    cursor.execute(INSERT_SQL, row)
                    summary["inserted"] += 1
                    batch_inserts += 1
                except Exception as e:
                    summary["failed"] += 1
                    err_msg = f"Row {i} insert failed: {e}"
                    logger.error(err_msg)
                    summary["failed_rows"].append((i, row, str(e)))
                    # Optionally continue; don’t raise so other rows still insert

                # 3) Commit in batches for safety + performance
                if batch_inserts >= batch_size:
                    conn.commit()
                    batch_inserts = 0

            # Final commit for remainder
            conn.commit()

    except Exception as e:
        # Connection-level or cursor-level error
        logger.exception(f"DB error: {e}")
        # Don't re-raise; return summary so you still see what happened

    return summary

def main():
    try:
        access_key = ACCESS_KEY
        secret = SECRET
        init_date = datetime(2025,5,1).date()
        end_date_month = datetime(2025,5,30).date()

        while True:
            if(init_date <= end_date_month):
                logger.info("{} OBTENCION DE LA DATA INICIADA".format(init_date))
                eight_by_eight_data  = fetch_8x8_interactions(access_key, secret, init_date)
                logger.info("INSERCION COMENZADA")
                insert_8x8_interactions(eight_by_eight_data)
                logger.info("INSERCION COMPLETADA")
                print("{} INSERCION COMPLETADA".format(init_date))
                init_date = init_date + timedelta(days=1)
            else:
                break
            

    except Exception as e:
        logger.error(e)
        sys.exit()

main()
