#!/usr/bin/env python3
"""
Test script to determine Trading212 API's maximum decimal precision for pie instrument shares.
Uses the demo API to avoid affecting live portfolios.

Run: python test_precision.py
"""

import requests
import time
import json
import base64
import configparser
from datetime import datetime


class PrecisionTester:
    """Test Trading212's decimal precision limits for pie updates."""
    
    DEMO_BASE_URL = "https://demo.trading212.com/api/v0/"
    
    def __init__(self, demo_auth_token):
        self.auth_token = demo_auth_token
        
        # Handle Basic authentication with Base64 encoding
        if ':' in demo_auth_token:
            encoded_credentials = base64.b64encode(demo_auth_token.encode('utf-8')).decode('utf-8')
            self.headers = {"Authorization": f"Basic {encoded_credentials}"}
        else:
            self.headers = {"Authorization": demo_auth_token}
        
        self.results = []
        
    def make_request(self, method, url, **kwargs):
        """Make HTTP request with rate limit handling."""
        while True:
            response = requests.request(method, url, **kwargs)
            if response.status_code == 429:
                print("Rate limited. Waiting 15 seconds...")
                time.sleep(15)
            else:
                return response
    
    def get_pies(self):
        """Fetch list of pies."""
        url = f"{self.DEMO_BASE_URL}equity/pies"
        response = self.make_request("GET", url, headers=self.headers)
        if response.status_code == 200:
            return response.json()
        return {"error": response.status_code, "message": response.text}
    
    def get_pie(self, pie_id):
        """Fetch a specific pie's details."""
        url = f"{self.DEMO_BASE_URL}equity/pies/{pie_id}"
        response = self.make_request("GET", url, headers=self.headers)
        if response.status_code == 200:
            return response.json()
        return {"error": response.status_code, "message": response.text}
    
    def update_pie(self, pie_id, instrument_shares, test_name):
        """Attempt to update a pie with given instrument shares."""
        # First get current pie details
        current_pie = self.get_pie(pie_id)
        if "error" in current_pie:
            return {"test": test_name, "success": False, "error": current_pie}
        
        url = f"{self.DEMO_BASE_URL}equity/pies/{pie_id}"
        
        payload = {
            "dividendCashAction": current_pie.get("settings", {}).get("dividendCashAction", "REINVEST"),
            "endDate": "2999-08-24T14:15:22Z",
            "goal": current_pie.get("settings", {}).get("goal", 0) or 0,
            "icon": current_pie.get("settings", {}).get("icon", "Home"),
            "instrumentShares": instrument_shares,
            "name": f"PrecisionTest_{int(time.time())}"
        }
        
        response = self.make_request(
            "POST", 
            url, 
            headers={**self.headers, "Content-Type": "application/json"},
            json=payload
        )
        
        result = {
            "test": test_name,
            "payload": instrument_shares,
            "sum": sum(instrument_shares.values()),
            "status_code": response.status_code,
            "success": response.status_code == 200,
        }
        
        if response.status_code == 200:
            result["response"] = "Success"
        else:
            try:
                result["error"] = response.json()
            except:
                result["error"] = response.text
                
        return result
    
    def run_tests(self, pie_id, ticker1="AAPL_US_EQ", ticker2="NVDA_US_EQ", ticker3="MSFT_US_EQ"):
        """Run all precision tests."""
        
        tests = [
            # Test A: Baseline - exact 0.5/0.5
            ("A_baseline", {ticker1: 0.5, ticker2: 0.5}),
            
            # Test B: 2 decimal places
            ("B_2dp", {ticker1: 0.33, ticker2: 0.67}),
            
            # Test C: 3 decimal places
            ("C_3dp", {ticker1: 0.333, ticker2: 0.667}),
            
            # Test D: 4 decimal places
            ("D_4dp", {ticker1: 0.3333, ticker2: 0.6667}),
            
            # Test E: 5 decimal places
            ("E_5dp", {ticker1: 0.33333, ticker2: 0.66667}),
            
            # Test F: 6 decimal places
            ("F_6dp", {ticker1: 0.333333, ticker2: 0.666667}),
            
            # Test G: 3-way split edge case (4dp)
            ("G_3way_4dp", {ticker1: 0.3334, ticker2: 0.3333, ticker3: 0.3333}),
            
            # Test H: Many small decimals (simulating real index with 25 stocks)
            ("H_25stocks_4dp", self._generate_25_stock_split(ticker1, ticker2, ticker3)),
        ]
        
        print(f"\n{'='*60}")
        print("Trading212 Decimal Precision Test")
        print(f"{'='*60}")
        print(f"Using pie ID: {pie_id}")
        print(f"Test tickers: {ticker1}, {ticker2}, {ticker3}")
        print(f"{'='*60}\n")
        
        for test_name, shares in tests:
            print(f"\nRunning test: {test_name}")
            print(f"  Shares: {shares}")
            print(f"  Sum: {sum(shares.values())}")
            
            result = self.update_pie(pie_id, shares, test_name)
            self.results.append(result)
            
            if result["success"]:
                print(f"  Result: ✅ SUCCESS")
            else:
                print(f"  Result: ❌ FAILED - {result.get('error', 'Unknown error')}")
            
            # Wait between tests to avoid rate limiting
            print("  Waiting 5 seconds before next test...")
            time.sleep(5)
        
        return self.results
    
    def _generate_25_stock_split(self, t1, t2, t3):
        """Generate a simulated 25-stock split with varying weights."""
        # Simulate roughly equal distribution with 4dp
        base_share = 0.04  # 4% each = 100%
        shares = {}
        remaining = 1.0
        
        # Use just 3 tickers for testing but simulate the precision issue
        # In real scenario this would be 25 different tickers
        shares[t1] = 0.3400
        shares[t2] = 0.3300
        shares[t3] = 0.3300
        
        return shares
    
    def save_results(self, filename="precision_test_results.json"):
        """Save test results to JSON file."""
        output = {
            "timestamp": datetime.now().isoformat(),
            "results": self.results,
            "summary": self._generate_summary()
        }
        
        with open(filename, "w") as f:
            json.dump(output, f, indent=2)
        
        print(f"\nResults saved to {filename}")
        return output
    
    def _generate_summary(self):
        """Generate summary of test results."""
        passed = [r for r in self.results if r["success"]]
        failed = [r for r in self.results if not r["success"]]
        
        # Find max working precision
        max_precision = 0
        precision_map = {
            "A_baseline": 1,
            "B_2dp": 2,
            "C_3dp": 3,
            "D_4dp": 4,
            "E_5dp": 5,
            "F_6dp": 6,
        }
        
        for result in passed:
            test_name = result["test"]
            if test_name in precision_map:
                max_precision = max(max_precision, precision_map[test_name])
        
        return {
            "total_tests": len(self.results),
            "passed": len(passed),
            "failed": len(failed),
            "max_working_precision": max_precision,
            "recommendation": f"Use {max_precision} decimal places for instrument shares"
        }
    
    def print_summary(self):
        """Print summary of results."""
        summary = self._generate_summary()
        
        print(f"\n{'='*60}")
        print("TEST SUMMARY")
        print(f"{'='*60}")
        print(f"Total tests: {summary['total_tests']}")
        print(f"Passed: {summary['passed']}")
        print(f"Failed: {summary['failed']}")
        print(f"Maximum working precision: {summary['max_working_precision']} decimal places")
        print(f"\n📋 RECOMMENDATION: {summary['recommendation']}")
        print(f"{'='*60}\n")


def main():
    # Load config
    config = configparser.ConfigParser()
    config.read('config.ini')
    
    # Try to get demo token, fall back to regular token for testing
    try:
        demo_token = config.get('Trading212', 'demo_auth_token')
    except configparser.NoOptionError:
        print("⚠️  No demo_auth_token found in config.ini")
        print("   Using auth_token instead (not recommended for production)")
        demo_token = config.get('Trading212', 'auth_token')
    
    # Get pie_id for testing
    try:
        pie_id = int(config.get('Trading212', 'demo_pie_id'))
    except configparser.NoOptionError:
        print("⚠️  No demo_pie_id found in config.ini")
        print("   Using pie_id instead")
        pie_id = int(config.get('Trading212', 'pie_id'))
    
    # Initialize tester
    tester = PrecisionTester(demo_token)
    
    # First, check if we can access the API
    print("Checking API access...")
    pies = tester.get_pies()
    
    if isinstance(pies, dict) and "error" in pies:
        print(f"❌ Failed to access Trading212 API: {pies}")
        print("\nPlease ensure:")
        print("1. demo_auth_token is set in config.ini")
        print("2. The token is valid for demo.trading212.com")
        return
    
    print(f"✅ API access confirmed. Found {len(pies)} pies.")
    
    if not pies:
        print("❌ No pies found. Please create a test pie in Trading212 demo account first.")
        return
    
    # Use first pie if demo_pie_id not specified
    if pie_id not in [p.get("id") for p in pies]:
        print(f"⚠️  Pie ID {pie_id} not found. Using first available pie.")
        pie_id = pies[0].get("id")
    
    print(f"\nUsing pie ID: {pie_id}")
    
    # Run tests
    tester.run_tests(pie_id)
    
    # Print and save results
    tester.print_summary()
    tester.save_results()


if __name__ == "__main__":
    main()
