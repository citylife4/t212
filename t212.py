import requests
import os
import json
import time
import argparse
import base64
from pprint import pprint
from bs4 import BeautifulSoup
import random
import configparser
import asyncio
import csv
import string
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

# Optional telegram support
try:
    from telegram import Bot
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False
    print("Warning: telegram module not installed. Telegram notifications disabled.")

class Trading212API:
    LIVE_BASE_URL = "https://live.trading212.com/api/v0/"
    DEMO_BASE_URL = "https://demo.trading212.com/api/v0/"
    
    def __init__(self, auth_token, telegram_token=None, telegram_chat_id=None, 
                 use_demo=False, telegram_enabled=True, ticker_overrides=None):
        """
        Initialize the API client with an authorization token.
        :param auth_token: The authorization token (api_key:api_secret format or pre-encoded).
        :param telegram_token: Telegram bot token for notifications.
        :param telegram_chat_id: Telegram chat ID for notifications.
        :param use_demo: If True, use demo API instead of live.
        :param telegram_enabled: If False, disable all Telegram notifications.
        :param ticker_overrides: Dict of name -> ticker manual mappings.
        """
        self.auth_token = auth_token
        
        # Handle Basic authentication with Base64 encoding
        # If token contains ':', it's in api_key:api_secret format and needs encoding
        if ':' in auth_token:
            encoded_credentials = base64.b64encode(auth_token.encode('utf-8')).decode('utf-8')
            self.headers = {
                "Authorization": f"Basic {encoded_credentials}"
            }
        else:
            # Legacy format - use as-is
            self.headers = {
                "Authorization": auth_token
            }
        
        self._instruments_cache = None
        self.telegram_token = telegram_token
        self.telegram_chat_id = telegram_chat_id
        self.use_demo = use_demo
        self.telegram_enabled = telegram_enabled
        self.ticker_overrides = ticker_overrides or {}
        
        # Set BASE_URL based on mode
        self.BASE_URL = self.DEMO_BASE_URL if use_demo else self.LIVE_BASE_URL
        
        mode = "DEMO" if use_demo else "LIVE"
        print(f"Trading212API initialized in {mode} mode")
        print(f"Telegram notifications: {'enabled' if telegram_enabled else 'disabled'}")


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

    def get_instruments(self, store='json', max_age_hours=24):
        """
        Fetch the list of instruments from the Trading 212 API.
        Cache the result to avoid multiple API calls or store in a JSON file if specified.
        :param store: Specify 'json' to store the result in a JSON file.
        :param max_age_hours: Maximum age of cached file in hours before refresh (default 24).
        :return: A list of instruments or an error message.
        """
        # Return from memory cache if available
        if self._instruments_cache is not None:
            return self._instruments_cache
            
        json_file_path = "instruments.json"
        
        if store == 'json':
            # Check if the JSON file exists and is not too old
            if os.path.exists(json_file_path):
                file_age_hours = (time.time() - os.path.getmtime(json_file_path)) / 3600
                if file_age_hours < max_age_hours:
                    with open(json_file_path, "r") as file:
                        instruments = json.load(file)
                        print(f"Using cached instruments.json ({len(instruments)} instruments, {file_age_hours:.1f}h old)")
                        self._instruments_cache = instruments
                        return instruments
                else:
                    print(f"instruments.json is {file_age_hours:.1f}h old (max {max_age_hours}h), refreshing...")

        url = f"{self.BASE_URL}equity/metadata/instruments"
        print("Fetching fresh instruments list from API...")
        response = self.make_request("GET", url, headers=self.headers)

        if response.status_code == 200:
            instruments = response.json()
            print(f"Downloaded {len(instruments)} instruments from API")
            
            # Always cache to memory
            self._instruments_cache = instruments

            if store == 'json':
                with open(json_file_path, "w") as file:
                    json.dump(instruments, file)
                print(f"Saved to {json_file_path}")

            return instruments
        else:
            return {"error": response.status_code, "message": response.text}

    def search_ticker_by_name(self, name):
        """
        Search for a ticker by the instrument name.
        First checks ticker_overrides config, then searches API.
        :param name: The name of the instrument to search for.
        :return: The ticker of the instrument or an error message if not found.
        """
        # Check ticker overrides first
        name_lower = name.lower().strip()
        if name_lower in self.ticker_overrides:
            override_ticker = self.ticker_overrides[name_lower]
            print(f"Using ticker override for '{name}': {override_ticker}")
            return override_ticker
        
        instruments = self.get_instruments()

        if "error" in instruments:
            return instruments
        
        list_of_instruments = []
        for instrument in instruments:
            if instrument.get("name").lower() == name_lower:
                list_of_instruments.append(instrument)

        # get the instrument that as currency code USD
        if not list_of_instruments:
            return {"error": "Instrument not found", "name": name}
        
        if len(list_of_instruments) == 1:
            return list_of_instruments[0].get("ticker")
        
        # If multiple instruments found, return the one with currency code EUR
        # or the first one if none has EUR currency code
        eur_instruments = [instrument for instrument in list_of_instruments if instrument.get("currencyCode") == "EUR"]
        if eur_instruments:
            return eur_instruments[0].get("ticker")
        
        # Fall back to any instrument with a valid currency code
        valid_instruments = [instrument for instrument in list_of_instruments if instrument.get("currencyCode") is not None]
        if not valid_instruments:
            return {"error": "No instruments found with a valid currency code", "name": name}
        
        return valid_instruments[0].get("ticker")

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
        
        #if self.telegram_token and self.telegram_chat_id:
            # Send the CSV file via Telegram
         #   self.send_message_via_telegram("Pie update request for Trading212",
         #                               self.telegram_token,
         #                               self.telegram_chat_id)
         #   self.send_message_via_telegram(csvString,
         #                               self.telegram_token,
         #                               self.telegram_chat_id)
         #   self.send_file_via_telegram(csv_file_path,
         #                               self.telegram_token,
         #                               self.telegram_chat_id)
        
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
            result = response_update.json()
            result["_diff_data"] = csv_diff_data  # Include diff data for notifications
            return result
        else:
            print(response_update)
            return {"error": response_update.status_code, "message": response_update.text}

    def send_file_via_telegram(self, file_path, bot_token, chat_id):
        if not TELEGRAM_AVAILABLE:
            print("Telegram not available - skipping file send")
            return
        if not self.telegram_enabled:
            return
        try:
            bot = Bot(token=bot_token)
            with open(file_path, 'rb') as file:
                asyncio.run(bot.send_document(chat_id=chat_id, document=file))
            print(f"File {file_path} sent successfully via Telegram.")
        except Exception as e:
            print(f"Failed to send file {file_path} via Telegram: {e}")

    # send a message via Telegram
    def send_message_via_telegram(self, message, bot_token, chat_id):
        if not TELEGRAM_AVAILABLE:
            print("Telegram not available - skipping message send")
            return
        if not self.telegram_enabled:
            return
        try:
            bot = Bot(token=bot_token)
            asyncio.run(bot.send_message(chat_id=chat_id, text=message))
            print(f"Message sent successfully via Telegram: {message}")
        except Exception as e:
            print(f"Failed to send message via Telegram: {e}")
class Pie:
    """
    Manages pie composition with precise Decimal arithmetic.
    Uses higher internal precision (8dp) and rounds to API precision (default 4dp) only at output.
    """
    
    def __init__(self, api_client: Trading212API, decimal_precision=4):
        self.api_client = api_client
        self.decimal_precision = decimal_precision  # Final precision for API
        self.internal_precision = 8  # Higher internal precision
        self.tickers = {}  # Stores Decimal values

    def add_ticker(self, ticker, percentage):
        """Add or accumulate ticker percentage using Decimal."""
        if not isinstance(percentage, Decimal):
            percentage = Decimal(str(percentage))
        
        if ticker in self.tickers:
            self.tickers[ticker] += percentage
        else:
            self.tickers[ticker] = percentage

    def normalize_percentages(self):
        """
        Normalize percentages to sum exactly to 1 using precise Decimal arithmetic.
        Applies adjustment to largest ticker to ensure exact sum.
        """
        if not self.tickers:
            return
        
        total = sum(self.tickers.values())
        if total == 0:
            return
        
        # Normalize each ticker
        quantize_internal = Decimal(10) ** -self.internal_precision
        for ticker in self.tickers:
            self.tickers[ticker] = (self.tickers[ticker] / total).quantize(
                quantize_internal, rounding=ROUND_DOWN
            )
        
        # Calculate current sum and adjust largest ticker
        current_sum = sum(self.tickers.values())
        difference = Decimal('1') - current_sum
        
        if difference != 0:
            # Add difference to the largest ticker for minimal relative impact
            largest_ticker = max(self.tickers, key=self.tickers.get)
            self.tickers[largest_ticker] += difference
        
        # Verify sum
        final_sum = sum(self.tickers.values())
        if final_sum != Decimal('1'):
            print(f"Warning: Sum after normalization is {final_sum}, applying final correction")
            # Force correction on first ticker
            first_ticker = next(iter(self.tickers))
            self.tickers[first_ticker] += Decimal('1') - final_sum

    def distribute_remaining_percentage(self, remaining_percentage):
        """Distribute remaining percentage evenly among existing tickers."""
        if not isinstance(remaining_percentage, Decimal):
            remaining_percentage = Decimal(str(remaining_percentage))
        
        num_tickers = len(self.tickers)
        if num_tickers > 0:
            even_share = remaining_percentage / Decimal(num_tickers)
            for ticker in self.tickers:
                self.tickers[ticker] += even_share

    def get_api_format(self):
        """
        Convert internal Decimal tickers to float dict for API.
        Rounds to decimal_precision and ensures sum equals exactly 1.
        """
        quantize_api = Decimal(10) ** -self.decimal_precision
        
        # Round all values to API precision
        rounded = {}
        for ticker, value in self.tickers.items():
            rounded[ticker] = value.quantize(quantize_api, rounding=ROUND_DOWN)
        
        # Check sum and adjust
        current_sum = sum(rounded.values())
        difference = Decimal('1') - current_sum
        
        if difference != 0:
            # Add difference to largest ticker
            largest_ticker = max(rounded, key=rounded.get)
            rounded[largest_ticker] += difference
        
        # Convert to float for API
        result = {ticker: float(value) for ticker, value in rounded.items()}
        
        # Final verification
        final_sum = sum(result.values())
        print(f"API format sum: {final_sum} (should be 1.0)")
        
        return result

    def build_from_csv(self, csv_file):
        """Build pie from Morningstar holdings CSV using Decimal arithmetic."""
        remaining_percentage = Decimal('0')
        not_found = []
        
        try:
            with open(csv_file, "r") as infile:
                reader = csv.DictReader(infile)
                for row in reader:
                    name = row["ConstituentName"].lower()
                    # Use Decimal for precise percentage handling
                    percentage = Decimal(str(row["IndexWeight"]))
                    ticker = self.api_client.search_ticker_by_name(name)

                    if isinstance(ticker, dict) and "error" in ticker:
                        remaining_percentage += percentage
                        not_found.append((name, percentage))
                    else:
                        self.add_ticker(ticker, percentage)

            if not_found:
                print(f"\n⚠️  {len(not_found)} instruments not found:")
                for name, pct in not_found:
                    print(f"   - {name}: {pct}%")
                print(f"   Total {remaining_percentage}% will be redistributed\n")

            if remaining_percentage > 0:
                self.distribute_remaining_percentage(remaining_percentage)

            self.normalize_percentages()

            # Write debug CSV with Decimal values
            with open("pie_tickers.csv", "w", newline="") as outfile:
                writer = csv.writer(outfile)
                writer.writerow(["Ticker", "Percentage"])
                for ticker, percentage in self.tickers.items():
                    writer.writerow([ticker, str(percentage)])
            
            print(f"Built pie with {len(self.tickers)} tickers")
            
        except Exception as e:
            print(f"Error building pie from CSV: {e}")
            raise

    def update_pie_on_trading212(self, pie_id):
        """Update pie on Trading212 with current ticker allocations."""
        pies = self.api_client.get_pies()
        if pies and isinstance(pies, list):
            target_pie = next((pie for pie in pies if pie.get("id") == pie_id), None)
            if target_pie:
                # Convert Decimal tickers to API format (float with guaranteed sum=1)
                api_shares = self.get_api_format()
                update_response = self.api_client.update_pie(pie_id, api_shares)
                if "error" in update_response:
                    # Send error notification
                    self.api_client.send_message_via_telegram(
                        f"❌ Failed to update pie {pie_id}: {update_response}",
                        self.api_client.telegram_token,
                        self.api_client.telegram_chat_id
                    )
                    raise Exception(f"Failed to update pie on Trading212: {update_response}")
                elif "status" in update_response and update_response["status"] == "unchanged":
                    print("The pie already matches the provided instrument shares.")
                    # No Telegram notification for unchanged pies
                else:
                    print("Pie updated on Trading212")
                    # Build detailed change summary for Telegram
                    ticker_count = len(self.tickers)
                    diff_data = update_response.get("_diff_data", [])
                    
                    # Build change summary
                    added = [d for d in diff_data if d["ExpectedShare"] == 0]
                    removed = [d for d in diff_data if d["New_Shares"] == 0]
                    changed = [d for d in diff_data if d["ExpectedShare"] != 0 and d["New_Shares"] != 0]
                    
                    msg_parts = [f"✅ Pie {pie_id} updated successfully!", f"📊 {ticker_count} instruments allocated"]
                    
                    if added:
                        msg_parts.append(f"\n➕ Added ({len(added)}):")
                        for d in added[:5]:  # Limit to 5
                            msg_parts.append(f"  {d['Ticker']}: {d['New_Shares']:.2%}")
                        if len(added) > 5:
                            msg_parts.append(f"  ...and {len(added)-5} more")
                    
                    if removed:
                        msg_parts.append(f"\n➖ Removed ({len(removed)}):")
                        for d in removed[:5]:
                            msg_parts.append(f"  {d['Ticker']}")
                        if len(removed) > 5:
                            msg_parts.append(f"  ...and {len(removed)-5} more")
                    
                    if changed:
                        msg_parts.append(f"\n🔄 Changed ({len(changed)}):")
                        for d in changed[:10]:  # Limit to 10
                            old_pct = d['ExpectedShare']
                            new_pct = d['New_Shares']
                            arrow = "↑" if new_pct > old_pct else "↓"
                            msg_parts.append(f"  {d['Ticker']}: {old_pct:.2%} {arrow} {new_pct:.2%}")
                        if len(changed) > 10:
                            msg_parts.append(f"  ...and {len(changed)-10} more")
                    
                    self.api_client.send_message_via_telegram(
                        "\n".join(msg_parts),
                        self.api_client.telegram_token,
                        self.api_client.telegram_chat_id
                    )
            else:
                raise Exception(f"No pie found with ID: {pie_id}, pies: {pies}")
        else:
            raise Exception("No pies found on Trading212.")


class MorningstarScraper:
    """Scraper for Morningstar index holdings data."""
    
    API_BASE_URL = "https://indexes.morningstar.com/api/index-details/related-documents"

    def __init__(self, index_id, portfolio_id, currency="EUR", variant="TR", tab="overview"):
        """
        Initialize the scraper with index parameters.
        :param index_id: The Morningstar index ID (e.g., 'F00001JSYD').
        :param portfolio_id: The Morningstar portfolio ID (e.g., '3270596').
        :param currency: The currency parameter for the URL.
        :param variant: The variant parameter for the URL.
        :param tab: The tab parameter for the URL.
        """
        self.index_id = index_id
        self.portfolio_id = portfolio_id
        self.params = {
            "indexId": index_id,
            "portfolioId": portfolio_id,
            "currency": currency,
            "variant": variant,
            "tab": tab
        }
        print(f"MorningstarScraper initialized for index {index_id}")

    def get_full_holdings_link(self):
        """
        Fetch the holdings data from Morningstar API and extract the Full Holdings link.
        :return: The URL of the Full Holdings CSV or an error message.
        """
        response = requests.get(self.API_BASE_URL, params=self.params)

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
                    for s in strings_to_remove:
                        cleaned_name = cleaned_name.replace(s, "")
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
        try:
            with open(csv_file, "r") as infile:
                reader = csv.DictReader(infile)
                names = [row["ConstituentName"] for row in reader]
            return names
        except Exception as e:
            return {"error": str(e)}



def get_pie_sections(config):
    """Get all pie configuration sections from config."""
    return [s for s in config.sections() if s.startswith('Pie_')]


def load_ticker_overrides(config):
    """Load ticker overrides from config."""
    overrides = {}
    if config.has_section('TickerOverrides'):
        for name, ticker in config.items('TickerOverrides'):
            overrides[name.lower().strip()] = ticker.strip()
    return overrides


def update_pie_from_index(config, pie_section, api_client):
    """
    Update a single pie from its configured Morningstar index.
    
    :param config: ConfigParser object with configuration
    :param pie_section: Name of the pie section (e.g., 'Pie_Semiconductors')
    :param api_client: Trading212API client instance
    """
    # Get pie configuration
    pie_id = int(config.get(pie_section, 'pie_id'))
    index_id = config.get(pie_section, 'index_id')
    portfolio_id = config.get(pie_section, 'portfolio_id')
    pie_name = config.get(pie_section, 'name', fallback=pie_section)
    
    # Get decimal precision from settings
    decimal_precision = config.getint('Settings', 'decimal_precision', fallback=4)
    
    print(f"\n{'='*60}")
    print(f"Updating pie: {pie_name}")
    print(f"Pie ID: {pie_id}")
    print(f"Index ID: {index_id}")
    print(f"Decimal precision: {decimal_precision}")
    print(f"{'='*60}\n")
    
    # Initialize scraper with index parameters
    scraper = MorningstarScraper(index_id=index_id, portfolio_id=portfolio_id)
    
    # Fetch holdings
    full_holdings_link = scraper.get_full_holdings_link()
    
    if isinstance(full_holdings_link, dict) and "error" in full_holdings_link:
        print(f"Error fetching Full Holdings link: {full_holdings_link}")
        return False
    
    # Download and clean holdings
    scraper.download_csv(full_holdings_link)
    scraper.clean_constituent_names()
    
    # Build and update pie
    pie = Pie(api_client, decimal_precision=decimal_precision)
    pie.build_from_csv("cleaned_holdings.csv")
    pie.update_pie_on_trading212(pie_id)
    
    print(f"\n✅ Pie '{pie_name}' update completed\n")
    return True


def list_available_pies(config):
    """List all configured pies."""
    pie_sections = get_pie_sections(config)
    
    if not pie_sections:
        print("No pies configured in config.ini")
        print("Add sections like [Pie_Semiconductors] with pie_id, index_id, portfolio_id")
        return
    
    print("\nAvailable pies:")
    print("-" * 40)
    for section in pie_sections:
        name = config.get(section, 'name', fallback=section.replace('Pie_', ''))
        pie_id = config.get(section, 'pie_id')
        index_id = config.get(section, 'index_id')
        print(f"  {name}")
        print(f"    Pie ID: {pie_id}")
        print(f"    Index ID: {index_id}")
        print()


# Main entry point
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Trading212 Pie Manager - Update pies from Morningstar indexes",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python t212.py --pie Semiconductors     Update the Semiconductors pie
  python t212.py --pie all                Update all configured pies
  python t212.py --list                   List available pies
  python t212.py --pie Semiconductors --demo  Test with demo API
        """
    )
    parser.add_argument("--pie", type=str, help="Name of pie to update (e.g., 'Semiconductors') or 'all' for all pies")
    parser.add_argument("--list", action="store_true", help="List all configured pies")
    parser.add_argument("--demo", action="store_true", help="Use demo API (overrides config)")
    parser.add_argument("--no-telegram", action="store_true", help="Disable Telegram notifications (overrides config)")
    args = parser.parse_args()

    # Load configuration from config file
    config = configparser.ConfigParser()
    config.read('config.ini')
    
    # Handle --list
    if args.list:
        list_available_pies(config)
        exit(0)
    
    # Require --pie argument if not listing
    if not args.pie:
        parser.print_help()
        print("\n⚠️  Please specify a pie to update with --pie <name> or use --list to see available pies")
        exit(1)

    # Load settings
    use_demo = args.demo or config.getboolean('Settings', 'use_demo', fallback=False)
    telegram_enabled = not args.no_telegram and config.getboolean('Settings', 'telegram_enabled', fallback=True)
    
    # Get auth token based on mode
    if use_demo:
        auth_token = config.get('Trading212', 'demo_auth_token')
        if auth_token == 'YOUR_DEMO_TOKEN_HERE':
            print("❌ Demo token not configured. Please set demo_auth_token in config.ini")
            exit(1)
    else:
        auth_token = config.get('Trading212', 'live_auth_token')
    
    # Get telegram config
    telegram_token = config.get('Telegram', 'bot_token', fallback=None)
    telegram_chat_id = config.get('Telegram', 'chat_id', fallback=None)
    
    # Load ticker overrides
    ticker_overrides = load_ticker_overrides(config)
    if ticker_overrides:
        print(f"Loaded {len(ticker_overrides)} ticker overrides")
    
    # Initialize API client
    api_client = Trading212API(
        auth_token=auth_token,
        telegram_token=telegram_token,
        telegram_chat_id=telegram_chat_id,
        use_demo=use_demo,
        telegram_enabled=telegram_enabled,
        ticker_overrides=ticker_overrides
    )
    
    # Determine which pies to update
    pie_sections = get_pie_sections(config)
    
    if args.pie.lower() == 'all':
        # Update all pies
        pies_to_update = pie_sections
    else:
        # Find the specific pie section
        target_section = f"Pie_{args.pie}"
        if target_section not in pie_sections:
            # Try case-insensitive match
            for section in pie_sections:
                if section.lower() == target_section.lower():
                    target_section = section
                    break
            else:
                print(f"❌ Pie '{args.pie}' not found in config.ini")
                list_available_pies(config)
                exit(1)
        pies_to_update = [target_section]
    
    # Update pies
    success_count = 0
    for pie_section in pies_to_update:
        try:
            if update_pie_from_index(config, pie_section, api_client):
                success_count += 1
        except Exception as e:
            print(f"❌ Error updating {pie_section}: {e}")
    
    print(f"\n{'='*60}")
    print(f"Completed: {success_count}/{len(pies_to_update)} pies updated successfully")
    print(f"{'='*60}")
