import requests
import os
import json
import time
import argparse
from pprint import pprint
from bs4 import BeautifulSoup

class Trading212API:
    BASE_URL = "https://live.trading212.com/api/v0/"
    
    def __init__(self, auth_token):
        """
        Initialize the API client with an authorization token.
        :param auth_token: The authorization token obtained from Trading 212.
        """
        self.auth_token = auth_token
        self.headers = {
            "Authorization": self.auth_token
        }
        self._instruments_cache = None

    def make_request(self, method, url, **kwargs):
        """
        Make an HTTP request with a 30-second retry mechanism for 429 Too Many Requests errors.
        :param method: The HTTP method (e.g., 'GET', 'POST').
        :param url: The URL for the request.
        :param kwargs: Additional arguments to pass to the request (e.g., headers, json).
        :return: The response object.
        """
        while True:
            print(f"Making {method} request to {url} with headers: {kwargs.get('headers')}")
            response = requests.request(method, url, **kwargs)

            if response.status_code == 429:
                print("Too many requests. Waiting 15 seconds before retrying...")
                time.sleep(15)
            else:
                return response

    def get_pies(self):
        """
        Fetch the list of pies from the Trading 212 API.
        :return: A list of pies or an error message.
        """
        url = f"{self.BASE_URL}equity/pies"
        response = self.make_request("GET", url, headers=self.headers)

        if response.status_code == 200:
            return response.json()
        else:
            return {"error": response.status_code, "message": response.text}

    def get_instruments(self, store=None):
        """
        Fetch the list of instruments from the Trading 212 API.
        Cache the result to avoid multiple API calls or store in a JSON file if specified.
        :param store: Specify 'json' to store the result in a JSON file.
        :return: A list of instruments or an error message.
        """
        if store == 'json':
            json_file_path = "instruments.json"
            # Check if the JSON file already exists
            if os.path.exists(json_file_path):
                with open(json_file_path, "r") as file:
                    return json.load(file)

        elif self._instruments_cache is not None:
            return self._instruments_cache

        url = f"{self.BASE_URL}equity/metadata/instruments"
        response = self.make_request("GET", url, headers=self.headers)

        if response.status_code == 200:
            instruments = response.json()

            if store == 'json':
                with open(json_file_path, "w") as file:
                    json.dump(instruments, file)

            else:
                self._instruments_cache = instruments

            return instruments
        else:
            return {"error": response.status_code, "message": response.text}

    def search_ticker_by_name(self, name):
        """
        Search for a ticker by the instrument name.
        :param name: The name of the instrument to search for.
        :return: The ticker of the instrument or an error message if not found.
        """
        instruments = self.get_instruments()

        if "error" in instruments:
            return instruments

        for instrument in instruments:
            if instrument.get("name") == name:
                return instrument.get("ticker")

        return {"error": "Instrument not found", "name": name}

    def update_pie(self, pie_id, instrument_shares):
        """
        Update a pie by adding instruments while keeping existing values.
        :param pie_id: The ID of the pie to update.
        :param instrument_shares: A dictionary of instrument tickers and their respective shares.
        :return: The response from the API or an error message.
        """
        # Fetch the current pie details
        url_get_pie = f"{self.BASE_URL}equity/pies/{pie_id}"
        response_get = self.make_request("GET", url_get_pie, headers=self.headers)

        if response_get.status_code != 200:
            return {"error": response_get.status_code, "message": response_get.text}

        current_pie = response_get.json()
        print("Current pie details:", current_pie)
        # Merge existing instrument shares with the new ones
        existing_instrument_shares = current_pie.get("settings", {}).get("instrumentShares", {})
        if existing_instrument_shares is None:
            existing_instrument_shares = {}

        updated_instrument_shares = {**existing_instrument_shares, **instrument_shares}
        if current_pie.get("settings", {}).get("goal", 0) == None:
            current_pie["settings"]["goal"] = 0
        
        # Prepare the payload with updated instrument shares
        payload = {
            "dividendCashAction": current_pie.get("settings", {}).get("dividendCashAction", "REINVEST"),
            #"endDate": current_pie.get("settings", {}).get("endDate", "2019-08-24T14:15:22Z"),
            "endDate": "2019-08-24T14:15:22Z",
            "goal": current_pie.get("settings", {}).get("goal", 0),
            "icon": current_pie.get("settings", {}).get("icon", "string"),
            "instrumentShares": instrument_shares,
            "name": current_pie.get("settings", {}).get("name", "string")
        }
        print( payload)
        # Update the pie with the new payload
        response_update = self.make_request("POST", url_get_pie, 
                                            headers={**self.headers, "Content-Type": "application/json"}, 
                                            json=payload)

        if response_update.status_code == 200:
            return response_update.json()
        else:
            print(response_update)
            return {"error": response_update.status_code, "message": response_update.text}

class MorningstarScraper:
    BASE_URL = "https://indexes.morningstar.com/api/index-details/related-documents?indexId=F00001JSYD&portfolioId=3270596"

    def __init__(self, currency="EUR", variant="TR", tab="overview"):
        """
        Initialize the scraper with default query parameters.
        :param currency: The currency parameter for the URL.
        :param variant: The variant parameter for the URL.
        :param tab: The tab parameter for the URL.
        """
        self.params = {
            "currency": currency,
            "variant": variant,
            "tab": tab
        }

    def get_full_holdings_link(self):
        """
        Fetch the HTML from the Morningstar index page and extract the Full Holdings link.
        :return: The URL of the Full Holdings CSV or an error message.
        """
        response = requests.get(self.BASE_URL, params=self.params)

        if response.status_code != 200:
            return {"error": response.status_code, "message": "Failed to fetch the page."}


        return response.json()['fullHoldings']['url']



    def download_csv(self, link, output_file="holdings.csv"):
        """
        Download the CSV file from the provided link.
        :param link: The URL of the CSV file.
        :param output_file: The name of the file to save the CSV as.
        :return: Success message or an error message.
        """
        response = requests.get(link)

        if response.status_code == 200:
            with open(output_file, "wb") as file:
                file.write(response.content)
            return {"message": f"CSV downloaded successfully as {output_file}."}
        else:
            return {"error": response.status_code, "message": "Failed to download the CSV."}

    def clean_constituent_names(self, csv_file="holdings.csv", output_file="cleaned_holdings.csv"):
        """
        Clean the ConstituentName column in the CSV file by removing specific strings and punctuation.
        :param csv_file: The input CSV file containing the holdings.
        :param output_file: The output CSV file with cleaned ConstituentName values.
        :return: Success message or an error message.
        """
        import csv
        import string

        strings_to_remove = [", Inc", "Corporation", "Corp", "Common Stock", "Ltd", "NV", "PLC", "S.A.", "S.A.S.", "S.A.R.L.", "S.A.R.L.U.", "S.C.A.", "S.C.S.", "S.C.I.", "S.C.I.E.", "S.C.I.E.S.", "S.C.I.E.U.", "S.C.I.E.U.S.", "S.C.I.E.U.S.A.", "S.C.I.E.U.S.A.R.L.U."]
        punctuation_table = str.maketrans("", "", string.punctuation)
        print(f"Cleaning CSV file: {csv_file}")

        try:
            with open(csv_file, "r") as infile, open(output_file, "w", newline="") as outfile:
                reader = csv.DictReader(infile)
                fieldnames = reader.fieldnames
                writer = csv.DictWriter(outfile, fieldnames=fieldnames)

                writer.writeheader()
                for row in reader:
                    original_name = row["ConstituentName"]
                    cleaned_name = original_name
                    for string in strings_to_remove:
                        cleaned_name = cleaned_name.replace(string, "")
                    cleaned_name = cleaned_name.translate(punctuation_table)
                    row["ConstituentName"] = cleaned_name.strip()
                    writer.writerow(row)

            return {"message": f"Cleaned CSV saved as {output_file}."}
        except Exception as e:
            return {"error": str(e)}

    def get_constituent_names(self, csv_file="cleaned_holdings.csv"):
        """
        Extract only the ConstituentName values from the CSV file.
        :param csv_file: The input CSV file containing the holdings.
        :return: A list of ConstituentName values.
        """
        import csv

        try:
            with open(csv_file, "r") as infile:
                reader = csv.DictReader(infile)
                names = [row["ConstituentName"] for row in reader]
            return names
        except Exception as e:
            return {"error": str(e)}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Trading212 and Morningstar Utilities")
    parser.add_argument("--download_csv", action="store_true", help="Download the Full Holdings CSV from Morningstar.")
    args = parser.parse_args()

    if args.download_csv:
        scraper = MorningstarScraper()
        full_holdings_link = scraper.get_full_holdings_link()

        if isinstance(full_holdings_link, dict) and "error" in full_holdings_link:
            print("Error fetching Full Holdings link:", full_holdings_link)
        else:
            download_response = scraper.download_csv(full_holdings_link)
            download_response = scraper.clean_constituent_names()
            names = scraper.get_constituent_names()
            print(names)
    else:
        # Replace 'your_auth_token_here' with your actual authorization token
        auth_token = "22549399ZmobHVakUquyTAQEKhmAgJFCfAVIf"
        api_client = Trading212API(auth_token)

        # Fetch and print pies
        pies = api_client.get_pies()
        print(pies)

        # Fetch and print instruments
        instruments = api_client.get_instruments(store='json')

        # Fetch and search for a ticker by name
        ticker = api_client.search_ticker_by_name("Apple")
        print(ticker)

        # Fetch the first pie
        pies = api_client.get_pies()
        if pies and isinstance(pies, list):  # Ensure pies is a list
            if len(pies) > 0:
                first_pie_id = pies[0].get("id")

                # Use search_ticker_by_name to get tickers for Apple and Nvidia
                apple_ticker = api_client.search_ticker_by_name("Apple")
                nvidia_ticker = api_client.search_ticker_by_name("Nvidia")

                if "error" in apple_ticker or "error" in nvidia_ticker:
                    print("Error fetching tickers:", apple_ticker, nvidia_ticker)
                else:
                    # Define the instrument shares for Apple and Nvidia
                    instrument_shares = {
                        apple_ticker: 0.5,
                        nvidia_ticker: 0.5
                    }

                    # Update the first pie with the new instruments
                    if first_pie_id:
                        update_response = api_client.update_pie(first_pie_id, instrument_shares)
                        print(update_response)
                    else:
                        print("First pie ID not found.")
            else:
                print("Pies list is empty.")
        else:
            print("Failed to fetch pies or invalid response format.")