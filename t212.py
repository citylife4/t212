import requests
import os
import json
import time
import argparse
from pprint import pprint
from bs4 import BeautifulSoup
import random
import configparser
import asyncio
from telegram import Bot

class Trading212API:
    BASE_URL = "https://live.trading212.com/api/v0/"
    #BASE_URL = "https://demo.trading212.com/api/v0/"
    
    def __init__(self, auth_token, telegram_token=None, telegram_chat_id=None):
        """
        Initialize the API client with an authorization token.
        :param auth_token: The authorization token obtained from Trading 212.
        """
        self.auth_token = auth_token
        self.headers = {
            "Authorization": self.auth_token
        }
        self._instruments_cache = None
        self.telegram_token = telegram_token
        self.telegram_chat_id = telegram_chat_id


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
            if instrument.get("name").lower() == name:
                return instrument.get("ticker")

        return {"error": "Instrument not found", "name": name}

    def update_pie(self, pie_id, instrument_shares: dict):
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
        #print("Current pie details:", current_pie)
        # Merge existing instrument shares with the new ones
        existing_instrument_shares = current_pie.get("settings", {}).get("instrumentShares", {})
        if existing_instrument_shares is None:
            existing_instrument_shares = {}

        if current_pie.get("settings", {}).get("goal", 0) == None:
            current_pie["settings"]["goal"] = 0
        
        # assert if the sum of updated_instrument_shares is 1, return error if not
        total_percentage = sum(instrument_shares.values())
        if total_percentage != 1:
            return {"error": f"The sum of instrument shares must be 1. (Current sum: {total_percentage})"}
        
       

        current_instruments = current_pie.get("instruments", [])

        # Create CSV with the current_instruments tickets, and their expected shares, and the new expected shares alonside new instrument shares that are needed to be added
        csv_data = []
        for instrument in current_instruments:
            ticker = instrument.get("ticker")
            expected_share = instrument.get("expectedShare", 0)
            if ticker in instrument_shares:
                new_share = instrument_shares[ticker]
            else:
                new_share = 0
            
            csv_data.append({"Ticker": ticker, "ExpectedShare": expected_share,"New_Shares": new_share })
        for ticker, share in instrument_shares.items():
            if ticker not in [instrument.get("ticker") for instrument in current_instruments]:
                csv_data.append({"Ticker": ticker, "ExpectedShare": 0,"New_Shares": share})
        # Write the CSV data to a file
        csv_file_path = "current_instruments.csv"
        with open(csv_file_path, "w", newline="") as csvfile:
            import csv
            fieldnames = ["Ticker", "ExpectedShare", "New_Shares"]
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            for row in csv_data:
                writer.writerow(row)

        print(f"Current instruments and expected shares saved to {csv_file_path}")

        # Create a CSV with the tickets where the ExpectedShare is not equal to the New_Shares
        for row in csv_data:
            if row["ExpectedShare"] != row["New_Shares"]:
                csv_diff_data = [row for row in csv_data if row["ExpectedShare"] != row["New_Shares"]]
                break
        else:
            csv_diff_data = []
        # If no differences found, return a message
            
        # Write the CSV diff data to a file
        csv_diff_file_path = "current_instruments_diff.csv"
        with open(csv_diff_file_path, "w", newline="") as csvfile:
            import csv
            fieldnames = ["Ticker", "ExpectedShare", "New_Shares"]
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            for row in csv_diff_data:
                writer.writerow(row)
        print(f"Current instruments with differences saved to {csv_diff_file_path}")
        # If telegram_token and telegram_chat_id are provided, send the CSV file via Telegram

        # change csvfile list to a string where it contains the name of the ticket and the new expected share
        csvString = "\n".join([f"{item["Ticker"]}: {item["New_Shares"]} (old: {item["ExpectedShare"]})" for item in csv_diff_data])
        # Check if the pie already matches the provided instrument shares
        if all(
            any(
            instrument.get("ticker") == ticker and instrument.get("expectedShare") == share
            for instrument in current_instruments
            )
            for ticker, share in instrument_shares.items()
        ):
            return {"message": "The pie already matches the provided instrument shares.", "status": "unchanged"}
        # store last instruments in CSV file
        
        if self.telegram_token and self.telegram_chat_id:
            # Send the CSV file via Telegram
            self.send_message_via_telegram("Pie update request for Trading212",
                                        self.telegram_token,
                                        self.telegram_chat_id)
            self.send_message_via_telegram(csvString,
                                        self.telegram_token,
                                        self.telegram_chat_id)
            self.send_file_via_telegram(csv_file_path,
                                        self.telegram_token,
                                        self.telegram_chat_id)
        
        # Prepare the payload with updated instrument shares
        payload = {
            "dividendCashAction": current_pie.get("settings", {}).get("dividendCashAction", "REINVEST"),
            #"endDate": current_pie.get("settings", {}).get("endDate", "2019-08-24T14:15:22Z"),
            "endDate": "2999-08-24T14:15:22Z",
            "goal": current_pie.get("settings", {}).get("goal", 0),
            "icon": current_pie.get("settings", {}).get("icon", "string"),
            "instrumentShares": instrument_shares,
            "name": current_pie.get("settings", {}).get("name", "string")
        }

        # Modify the pie name to include or update a random number
        if "_" not in payload["name"]:
            payload["name"] += f"_{random.randint(1000, 9999)}"
        else:
            base_name, _ = payload["name"].rsplit("_", 1)
            payload["name"] = f"{base_name}_{random.randint(1000, 9999)}"

        #print(payload)
        
        
        
        # Update the pie with the new payload
        response_update = self.make_request("POST", url_get_pie, 
                                            headers={**self.headers, "Content-Type": "application/json"}, 
                                            json=payload)

        if response_update.status_code == 200:
            return response_update.json()
        else:
            print(response_update)
            return {"error": response_update.status_code, "message": response_update.text}

    def send_file_via_telegram(self, file_path, bot_token, chat_id):
        try:
            bot = Bot(token=bot_token)
            with open(file_path, 'rb') as file:
                asyncio.run(bot.send_document(chat_id=chat_id, document=file))
            print(f"File {file_path} sent successfully via Telegram.")
        except Exception as e:
            print(f"Failed to send file {file_path} via Telegram: {e}")

    # send a message via Telegram
    def send_message_via_telegram(self, message, bot_token, chat_id):
        try:
            bot = Bot(token=bot_token)
            asyncio.run(bot.send_message(chat_id=chat_id, text=message))
            print(f"Message sent successfully via Telegram: {message}")
        except Exception as e:
            print(f"Failed to send message via Telegram: {e}")
class Pie:
    def __init__(self, api_client: Trading212API):
        self.api_client = api_client
        self.rounding = 5
        self.tickers = {}

    def add_ticker(self, ticker, percentage):
        if ticker in self.tickers:
            self.tickers[ticker] += percentage
        else:
            self.tickers[ticker] = percentage

    def normalize_percentages(self):
        total_percentage = sum(self.tickers.values())
        for ticker in self.tickers:
            self.tickers[ticker] = round((self.tickers[ticker] / total_percentage), self.rounding )

        # Adjust to ensure the total percentage is exactly 1
        total_percentage = sum(self.tickers.values())
        if total_percentage != 1:
            difference = 1 - total_percentage
            # Distribute the difference to the first ticker
            first_ticker = next(iter(self.tickers))
            self.tickers[first_ticker] += round(difference, self.rounding)
        
        total_percentage = sum(self.tickers.values())
        if total_percentage != 1:
            raise ValueError(f"Total percentage after adjustment is not 1: {total_percentage}")
        

    def distribute_remaining_percentage(self, remaining_percentage):
        num_tickers = len(self.tickers)
        if num_tickers > 0:
            even_share = remaining_percentage / num_tickers
            for ticker in self.tickers:
                self.tickers[ticker] += even_share

    def build_from_csv(self, csv_file):
        import csv

        remaining_percentage = 0
        try:
            with open(csv_file, "r") as infile:
                reader = csv.DictReader(infile)
                for row in reader:
                    name = row["ConstituentName"].lower()
                    percentage = round(float(row["IndexWeight"]),self.rounding )
                    ticker = self.api_client.search_ticker_by_name(name)

                    if "error" in ticker:
                        remaining_percentage += percentage
                    else:
                        self.add_ticker(ticker, percentage)

            if remaining_percentage > 0:
                self.distribute_remaining_percentage(remaining_percentage)

            self.normalize_percentages()

            # Print the resulting tickers and their percentages on a CSV
            with open("pie_tickers.csv", "w", newline="") as outfile:
                writer = csv.writer(outfile)
                writer.writerow(["Ticker", "Percentage"])
                for ticker, percentage in self.tickers.items():
                    writer.writerow([ticker, percentage])
        except Exception as e:
            print(f"Error building pie from CSV: {e}")

    def update_pie_on_trading212(self, pie_id):
        pies = self.api_client.get_pies()
        if pies and isinstance(pies, list):
            target_pie = next((pie for pie in pies if pie.get("id") == pie_id), None)
            if target_pie:
                update_response = self.api_client.update_pie(pie_id, self.tickers)
                if "error" in update_response:
                    raise Exception(f"Failed to update pie on Trading212: {update_response}")
                elif "status" in update_response and update_response["status"] == "unchanged":
                    print("The pie already matches the provided instrument shares.")
                else:
                    print("Pie updated on Trading212")
            else:
                raise Exception(f"No pie found with ID: {pie_id}, pies: {pies}")
        else:
            raise Exception("No pies found on Trading212.")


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

        strings_to_remove = ["Inc", "Corporation", "Corp", "Common Stock", "Ltd", "NV ", "PLC", "S.A.", " Bearer Form", "Stocks", "Shares", "Holding"]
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
                    row["ConstituentName"] = cleaned_name.strip().lower()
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



# Example usage
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Trading212 and Morningstar Utilities")
    parser.add_argument("--update_pie", action="store_true", help="Download the Full Holdings CSV from Morningstar.")
    parser.add_argument("--test_pie", action="store_true", help="Download the Full Holdings CSV from Morningstar.")
    args = parser.parse_args()

    # Load configuration from config file
    config = configparser.ConfigParser()
    config.read('config.ini')

    auth_token = config.get('Trading212', 'auth_token')
    pie_id = int(config.get('Trading212', 'pie_id'))
    telegramtoken = config.get('Telegram', 'bot_token')
    telegramchatid = config.get('Telegram', 'chat_id')

    # Initialize API client with auth_token
    api_client = Trading212API(auth_token, telegram_token=telegramtoken, telegram_chat_id=telegramchatid)
    scraper = MorningstarScraper()

    #if args.update_pie:
    full_holdings_link = scraper.get_full_holdings_link()

    if isinstance(full_holdings_link, dict) and "error" in full_holdings_link:
        print("Error fetching Full Holdings link:", full_holdings_link)
    else:
        download_response = scraper.download_csv(full_holdings_link)
        download_response = scraper.clean_constituent_names()
        names = scraper.get_constituent_names()
        #print(names)

        # Search for constituent names in Trading212 instruments
        for name in names:
            ticker = api_client.search_ticker_by_name(name)
            if "error" in ticker:
                print(f"Error finding ticker for {name}: {ticker}")
            else:
                print(f"Ticker for {name}: {ticker}")

        # Create a Pie instance and build it from the CSV
        pie = Pie(api_client)
        pie.build_from_csv("cleaned_holdings.csv")
        pie.update_pie_on_trading212(pie_id)

        # Print the resulting tickers and their percentages
        #full_percentage = sum(pie.tickers.values())
        #print(f"Full percentage: {full_percentage}")
        #print("Generated Pie:")
        #for ticker, percentage in pie.tickers.items():
        #    print(f"{ticker}: {percentage}")
    #elif args.test_pie:
#
    #    # Fetch and print pies
    #    pies = api_client.get_pies()
    #    print(pies)
#
    #    # Fetch and print instruments
    #    instruments = api_client.get_instruments(store='json')
#
    #    # Fetch and search for a ticker by name
    #    ticker = api_client.search_ticker_by_name("Apple")
    #    print(ticker)
#
    #    # Fetch the first pie
    #    pies = api_client.get_pies()
    #    if pies and isinstance(pies, list):  # Ensure pies is a list
    #        if len(pies) > 0:
    #            first_pie_id = pies[0].get("id")
#
    #            # Use search_ticker_by_name to get tickers for Apple and Nvidia
    #            apple_ticker = api_client.search_ticker_by_name("Apple")
    #            nvidia_ticker = api_client.search_ticker_by_name("Nvidia")
#
    #            if "error" in apple_ticker or "error" in nvidia_ticker:
    #                print("Error fetching tickers:", apple_ticker, nvidia_ticker)
    #            else:
    #                # Define the instrument shares for Apple and Nvidia
    #                instrument_shares = {
    #                    apple_ticker: 0.5,
    #                    nvidia_ticker: 0.5
    #                }
#
    #                # Update the first pie with the new instruments
    #                if first_pie_id:
    #                    update_response = api_client.update_pie(first_pie_id, instrument_shares)
    #                    print(update_response)
    #                else:
    #                    print("First pie ID not found.")
    #        else:
    #            print("Pies list is empty.")
    #    else:
    #        print("Failed to fetch pies or invalid response format.")