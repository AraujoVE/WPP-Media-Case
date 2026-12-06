import requests
import json
import time
import sqlite3
import itertools
import datetime
import pandas as pd

with open("credenciais.json", "r") as file: credentials = json.load(file)

TOKEN_URL = credentials["url"]
CLIENT_ID = credentials["client_id"]
CLIENT_SECRET = credentials["client_secret"]
JWT_KEY = credentials["jwt_key"]

connection = sqlite3.connect("wpp.db")
cursor = connection.cursor()


def getToken():
    response = requests.post(
        TOKEN_URL, 
        json={
            "resource": "get_access_token",
            "credentials": {
                "grant_type": "client_credentials",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "jwt_key": JWT_KEY
            }
        },
        timeout=10
    )
    response.raise_for_status()
    return response.json()["access_token"]

def makePost(token, resource, body):
    jsonBody = ({
        "resource": resource,
        "access_token": token
    } | body)

    response = requests.post(
        TOKEN_URL,
        headers = {"Authorization": f"Bearer {token}"},
        json=jsonBody,
        timeout=10
    )

    response.raise_for_status()
    return response.json()

# São repreocessados apenas os últimos 60 dias devido às limitações descritas da API, as duplicatas são ignoradas devido a lógicas do código.
def generateReport(token):
    today = datetime.datetime.today().replace(hour=0, minute=0, second=0, microsecond=0)
    start = (today - datetime.timedelta(days=60)).strftime("%Y-%m-%d")
    end = (today - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    print(f"start day = {start}\nend day = {end}")

    reportBody = {
        "period": {
            "start": start,
            "end": end,
        }
    }

    processId = makePost(token, "generate_report", reportBody)["process_id"]
    return processId

def getData(token, processId, reportType):
    reportBody = {
        "report_type": reportType,
        "process_id": processId
    }

    reportResult = makePost(token, "get_data", reportBody)

    return reportResult


def waitReport(token, processId):
    reportBody = {"process_id": processId}
    totalSeconds = 0
    while(makePost(token, "check_report", reportBody)["ready"] == False):
        time.sleep(1)
        totalSeconds += 1
        if totalSeconds > 600: return False

    return True

def startTables():
    plannedTable = """CREATE TABLE IF NOT EXISTS
    planejado(planejado_id INTEGER PRIMARY KEY,origem TEXT NOT NULL, formato TEXT NOT NULL, objetivo TEXT NOT NULL, data TEXT NOT NULL, clicks_planejado REAL, receita_planejado REAL, UNIQUE (origem, formato, objetivo, data))"""

    transactionsTable = """CREATE TABLE IF NOT EXISTS
    transactions(transaction_id TEXT PRIMARY KEY NOT NULL, date TEXT, email TEXT, address TEXT, city TEXT, state TEXT, birthdate TEXT, zipcode TEXT, phone_number TEXT)"""

    productsTable = """CREATE TABLE IF NOT EXISTS
    products(SKU TEXT NOT NULL, transaction_id TEXT NOT NULL, description TEXT, product_price REAL, color TEXT, quantity INTEGER, PRIMARY KEY (transaction_id, SKU))"""

    mediaPerformanceTable = """CREATE TABLE IF NOT EXISTS
    media_performances(media_performance_id INTEGER PRIMARY KEY, date TEXT NOT NULL, platform TEXT NOT NULL, campaign_name TEXT NOT NULL, clicks INTEGER, impressions INTEGER, cost REAL, UNIQUE (date, platform, campaign_name))"""

    transactionProduct = """CREATE TABLE IF NOT EXISTS
    transaction_product(id INTEGER PRIMARY KEY, transaction_id TEXT NOT NULL, date TEXT, user_city TEXT, user_state TEXT, SKU TEXT NOT NULL, description TEXT, color TEXT, product_price REAL, quantity INTEGER, UNIQUE (transaction_id, SKU))"""

    cursor.execute(plannedTable)
    cursor.execute(transactionsTable)
    cursor.execute(productsTable)
    cursor.execute(mediaPerformanceTable)
    cursor.execute(transactionProduct)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions (date)")

def startViews():
    realizadoView = """CREATE VIEW IF NOT EXISTS realizado AS
    SELECT
        json_extract('["' || REPLACE(campaign_name, '_', '","') || '"]', '$[0]') AS origem,
        json_extract('["' || REPLACE(campaign_name, '_', '","') || '"]', '$[1]') AS formato,
        json_extract('["' || REPLACE(campaign_name, '_', '","') || '"]', '$[2]') AS objetivo,
        json_extract('["' || REPLACE(campaign_name, '_', '","') || '"]', '$[3]') AS audiencia,
        json_extract('["' || REPLACE(campaign_name, '_', '","') || '"]', '$[4]') AS regiao,
        date AS data,
        clicks,
        cost AS receita
    FROM media_performances
    WHERE date BETWEEN '2026-10-26' AND '2026-11-24'"""

    # O realiza_agrupado é feito pois como existem parâmetros a mais, pode ser que eles precisem ser somados para poderem ser cruzados corretamente.
    cruzamentoView = """CREATE VIEW IF NOT EXISTS cruzamento AS
    WITH realizado_agrupado AS (
        SELECT
            origem,
            formato,
            objetivo,
            data,
            SUM(clicks) AS clicks,
            SUM(receita) AS receita
        FROM realizado
        GROUP BY origem, formato, objetivo, data
    )
    SELECT
        COALESCE(r.origem, p.origem) AS origem,
        COALESCE(r.formato, p.formato) AS formato,
        COALESCE(r.objetivo, p.objetivo) AS objetivo,
        COALESCE(r.data, p.data) AS data,
        r.clicks,
        p.clicks_planejado,
        r.receita,
        p.receita_planejado
    FROM realizado_agrupado r
    FULL OUTER JOIN planejado p
        ON r.origem = p.origem
        AND r.formato = p.formato
        AND r.objetivo = p.objetivo
        AND r.data = p.data;"""

    cursor.execute(realizadoView)
    cursor.execute(cruzamentoView)


def insertMediaPerformances(mediaPerformances):
    cursor.executemany("""INSERT INTO media_performances (date, platform, campaign_name, clicks, impressions, cost)
    VALUES (:date, :platform, :campaign_name, :clicks, :impressions, :cost)
    ON CONFLICT (date, platform, campaign_name) DO NOTHING;""", mediaPerformances)

def insertTransactions(transactions):
    transactionsList = [{"transaction_id": k, "date": v["date"]}|v["user_data"] for k, v in transactions.items()]
    cursor.executemany("""INSERT INTO transactions (transaction_id, date, email, address, city, state, birthdate, zipcode, phone_number)
    VALUES (:transaction_id, :date, :email, :address, :city, :state, :birthdate, :zipcode, :phone_number)
    ON CONFLICT (transaction_id) DO NOTHING;""", transactionsList)

def insertProducts(products):
    productsList2d = [[{"transaction_id": p["transaction_id"]}|pel for pel in p["products"]] for p in products]
    productsList = list(itertools.chain.from_iterable(productsList2d))
    cursor.executemany("""INSERT INTO products (transaction_id, description, SKU, product_price, color, quantity)
    VALUES (:transaction_id, :description, :SKU, :product_price, :color, :quantity)
    ON CONFLICT (transaction_id, SKU) DO NOTHING;""", productsList)

# Restrição de dias para reduzir processamento desnecessário, 61 dias ao invés de 60 para ter uma margem de erro.
def joinTables():
    cursor.execute("""INSERT INTO transaction_product (transaction_id, date, user_city, user_state, SKU, description, color, product_price, quantity)
    SELECT transactions.transaction_id as transaction_id, date, city AS user_city, state AS user_state, SKU, description, color, product_price, quantity
    FROM transactions INNER JOIN products ON transactions.transaction_id = products.transaction_id WHERE transactions.date >= date('now', '-61 days')
    ON CONFLICT (transaction_id, SKU) DO NOTHING;""")

def updatePlanned():
    df = pd.read_csv("planejado.csv")
    plannedListAux = df.to_dict('records')
    plannedList = []
    for p in plannedListAux:
        minData = p["periodo_inicio"]
        maxData = p["periodo_fim"]
        dates = pd.date_range(start=minData, end=maxData, freq="D")
        strDates = [d.strftime("%Y-%m-%d") for d in dates]
        numberOfDates = len(strDates)
        for d in strDates:
            plannedList.append({
                "origem": p["origem"],
                "formato": p["formato"],
                "objetivo": p["objetivo"],
                "data": d,
                "clicks_planejado": round(p["clicks_planejado"]/numberOfDates, 4),
                "receita_planejado": round(p["receita_planejado"]/numberOfDates, 4)
            })

    cursor.executemany("""INSERT INTO planejado (origem, formato, objetivo, data, clicks_planejado, receita_planejado)
    VALUES (:origem, :formato, :objetivo, :data, :clicks_planejado, :receita_planejado)
    ON CONFLICT (origem, formato, objetivo, data) DO NOTHING;""", plannedList)

def main():
    try:
        # PARTE 1: Ingestão da API
        startTables()

        token = getToken()
        processId = generateReport(token)

        if not waitReport(token, processId):
            print("Report took more than 10 minutes to be ready.")
            return

        mediaPerformances = getData(token, processId, "media_performance")
        transactions = getData(token, processId, "transactions")
        products = getData(token, processId, "products")

        insertMediaPerformances(mediaPerformances)
        insertTransactions(transactions)
        insertProducts(products)

        joinTables()
        # PARTE 2: Cruzamento dos dados
        updatePlanned()
        startViews()
        connection.commit()
        print(f"O process id utilizado foi: {processId}")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

if __name__ == "__main__":
    main()

