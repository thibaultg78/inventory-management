"""
Tests for restocking API endpoints.
"""
from datetime import date, timedelta

import pytest

import main


@pytest.fixture(autouse=True)
def reset_restock_orders():
    """Submitted restocking orders live in memory: start each test with none."""
    main.restock_orders.clear()
    yield
    main.restock_orders.clear()


def get_forecasts_by_sku(client):
    return {f["item_sku"]: f for f in client.get("/api/demand").json()}


class TestRestockRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_get_recommendations(self, client):
        """Test getting recommendations returns the expected structure."""
        response = client.get("/api/restocking/recommendations?budget=1000")
        assert response.status_code == 200

        data = response.json()
        for field in ["budget", "total_cost", "remaining_budget", "max_recommended_cost", "items"]:
            assert field in data
        assert isinstance(data["items"], list)
        assert len(data["items"]) > 0

        for item in data["items"]:
            for field in ["item_sku", "item_name", "trend", "quantity", "unit_cost", "line_total", "lead_time_days"]:
                assert field in item
            assert isinstance(item["quantity"], int)
            assert item["quantity"] > 0
            assert isinstance(item["lead_time_days"], int)

    def test_recommendations_stay_within_budget(self, client):
        """Test that the total cost never exceeds the budget."""
        for budget in [0, 50, 333.33, 1000, 2500, 1_000_000]:
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
            assert data["total_cost"] <= budget + 0.01
            assert abs(data["remaining_budget"] - (budget - data["total_cost"])) < 0.01

    def test_recommendations_line_total_calculation(self, client):
        """Test that line totals and total cost add up."""
        data = client.get("/api/restocking/recommendations?budget=2000").json()

        for item in data["items"]:
            assert abs(item["line_total"] - item["quantity"] * item["unit_cost"]) < 0.01
        assert abs(data["total_cost"] - sum(i["line_total"] for i in data["items"])) < 0.01

    def test_recommendation_quantity_is_demand_gap(self, client):
        """Test that with an unlimited budget each item restocks its full demand gap."""
        forecasts = get_forecasts_by_sku(client)
        data = client.get("/api/restocking/recommendations?budget=1000000").json()

        for item in data["items"]:
            f = forecasts[item["item_sku"]]
            assert item["quantity"] == f["forecasted_demand"] - f["current_demand"]

    def test_recommendations_exclude_items_without_demand_gap(self, client):
        """Test that items with flat or falling forecasts are never recommended."""
        forecasts = get_forecasts_by_sku(client)
        data = client.get("/api/restocking/recommendations?budget=1000000").json()

        recommended = {i["item_sku"] for i in data["items"]}
        for sku, f in forecasts.items():
            if f["forecasted_demand"] <= f["current_demand"]:
                assert sku not in recommended

    def test_recommendations_priority_order(self, client):
        """Test that increasing-trend items come first, then largest gap."""
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        rank = {"increasing": 0, "stable": 1, "decreasing": 2}
        forecasts = get_forecasts_by_sku(client)

        keys = [
            (rank[i["trend"]], -(forecasts[i["item_sku"]]["forecasted_demand"] - forecasts[i["item_sku"]]["current_demand"]))
            for i in data["items"]
        ]
        assert keys == sorted(keys)

    def test_small_budget_partially_fills_top_item(self, client):
        """Test that a small budget buys as many units of the top item as it can."""
        full = client.get("/api/restocking/recommendations?budget=1000000").json()
        top = full["items"][0]
        budget = top["unit_cost"] * 3 + 0.01

        data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
        assert data["items"][0]["item_sku"] == top["item_sku"]
        assert data["items"][0]["quantity"] == 3

    def test_max_recommended_cost_matches_unlimited_budget(self, client):
        """Test that max_recommended_cost is the cost of restocking everything."""
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        assert abs(data["max_recommended_cost"] - data["total_cost"]) < 0.01

        at_max = client.get(f"/api/restocking/recommendations?budget={data['max_recommended_cost']}").json()
        assert len(at_max["items"]) == len(data["items"])

    def test_zero_budget_returns_no_items(self, client):
        """Test that a zero budget recommends nothing."""
        data = client.get("/api/restocking/recommendations?budget=0").json()
        assert data["items"] == []
        assert data["total_cost"] == 0

    def test_recommendations_require_budget(self, client):
        """Test that the budget parameter is required."""
        response = client.get("/api/restocking/recommendations")
        assert response.status_code == 422

    def test_recommendations_reject_negative_budget(self, client):
        """Test that a negative budget is rejected."""
        response = client.get("/api/restocking/recommendations?budget=-10")
        assert response.status_code == 422


class TestRestockOrders:
    """Test suite for /api/restocking/orders."""

    def test_get_restock_orders_empty(self, client):
        """Test that no orders exist before any is submitted."""
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restock_order(self, client):
        """Test submitting a restocking order."""
        forecasts = get_forecasts_by_sku(client)
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 10}, {"item_sku": "PSU-501", "quantity": 2}]}

        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        assert len(order["items"]) == 2

        expected_total = 10 * forecasts["WDG-001"]["unit_cost"] + 2 * forecasts["PSU-501"]["unit_cost"]
        assert abs(order["total_value"] - expected_total) < 0.01

    def test_restock_order_lead_time_and_delivery(self, client):
        """Test that lead time is the slowest item's and delivery date follows from it."""
        forecasts = get_forecasts_by_sku(client)
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 5}, {"item_sku": "SNR-420", "quantity": 1}]}

        order = client.post("/api/restocking/orders", json=payload).json()

        expected_lead = max(forecasts["GSK-203"]["lead_time_days"], forecasts["SNR-420"]["lead_time_days"])
        assert order["lead_time_days"] == expected_lead
        assert order["order_date"] == date.today().isoformat()
        assert order["expected_delivery"] == (date.today() + timedelta(days=expected_lead)).isoformat()

    def test_restock_order_uses_server_prices(self, client):
        """Test that unit costs come from the forecast data, not the client."""
        forecasts = get_forecasts_by_sku(client)
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 4, "unit_cost": 0.01}]}

        order = client.post("/api/restocking/orders", json=payload).json()
        assert order["items"][0]["unit_cost"] == forecasts["WDG-001"]["unit_cost"]

    def test_submitted_orders_are_listed_newest_first(self, client):
        """Test that submitted orders appear in the list, newest first."""
        first = client.post("/api/restocking/orders", json={"items": [{"item_sku": "WDG-001", "quantity": 1}]}).json()
        second = client.post("/api/restocking/orders", json={"items": [{"item_sku": "FLT-405", "quantity": 1}]}).json()

        data = client.get("/api/restocking/orders").json()
        assert [o["id"] for o in data] == [second["id"], first["id"]]
        assert first["order_number"] != second["order_number"]

    def test_order_from_recommendations(self, client):
        """Test the full flow: recommend within a budget, then place that order."""
        rec = client.get("/api/restocking/recommendations?budget=1500").json()
        payload = {"items": [{"item_sku": i["item_sku"], "quantity": i["quantity"]} for i in rec["items"]]}

        order = client.post("/api/restocking/orders", json=payload).json()
        assert abs(order["total_value"] - rec["total_cost"]) < 0.01
        assert order["total_value"] <= 1500

    def test_create_restock_order_unknown_sku(self, client):
        """Test that an unknown SKU is rejected and nothing is stored."""
        response = client.post("/api/restocking/orders", json={"items": [{"item_sku": "NOPE-999", "quantity": 1}]})
        assert response.status_code == 400
        assert "NOPE-999" in response.json()["detail"]
        assert client.get("/api/restocking/orders").json() == []

    def test_create_restock_order_empty_items(self, client):
        """Test that an order with no items is rejected."""
        response = client.post("/api/restocking/orders", json={"items": []})
        assert response.status_code == 422

    def test_create_restock_order_invalid_quantity(self, client):
        """Test that zero or negative quantities are rejected."""
        for quantity in [0, -5]:
            response = client.post("/api/restocking/orders", json={"items": [{"item_sku": "WDG-001", "quantity": quantity}]})
            assert response.status_code == 422


class TestDemandForecastRestockFields:
    """The forecast data now carries cost and lead time for restocking."""

    def test_demand_forecasts_have_cost_and_lead_time(self, client):
        """Test that every forecast has a positive unit cost and lead time."""
        data = client.get("/api/demand").json()
        assert len(data) > 0
        for f in data:
            assert isinstance(f["unit_cost"], (int, float))
            assert f["unit_cost"] > 0
            assert isinstance(f["lead_time_days"], int)
            assert f["lead_time_days"] > 0
