"""
Tests for reports API endpoints.
"""
import pytest


class TestQuarterlyReports:
    """Test suite for GET /api/reports/quarterly."""

    def test_get_quarterly_reports(self, client):
        """Test getting quarterly reports returns the expected structure."""
        response = client.get("/api/reports/quarterly")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0
        for q in data:
            for field in ["quarter", "total_orders", "total_revenue", "delivered_orders",
                          "avg_order_value", "fulfillment_rate"]:
                assert field in q
            assert 0 <= q["fulfillment_rate"] <= 100

    def test_quarterly_totals_match_orders(self, client):
        """Test that quarterly totals add up to the orders endpoint."""
        orders = client.get("/api/orders").json()
        data = client.get("/api/reports/quarterly").json()

        assert sum(q["total_orders"] for q in data) == len(orders)
        assert abs(sum(q["total_revenue"] for q in data) - sum(o["total_value"] for o in orders)) < 0.01

    def test_quarterly_avg_order_value_calculation(self, client):
        """Test that average order value is revenue divided by orders."""
        for q in client.get("/api/reports/quarterly").json():
            assert abs(q["avg_order_value"] - q["total_revenue"] / q["total_orders"]) < 0.01

    def test_quarterly_sorted_by_quarter(self, client):
        """Test that quarters come back in order."""
        quarters = [q["quarter"] for q in client.get("/api/reports/quarterly").json()]
        assert quarters == sorted(quarters)

    @pytest.mark.parametrize("query, key, value", [
        ("warehouse=Tokyo", "warehouse", "Tokyo"),
        ("category=Sensors", "category", "Sensors"),
        ("status=Delivered", "status", "Delivered"),
    ])
    def test_quarterly_respects_filters(self, client, query, key, value):
        """Test that each filter narrows the report to the matching orders."""
        orders = client.get(f"/api/orders?{query}").json()
        data = client.get(f"/api/reports/quarterly?{query}").json()

        assert sum(q["total_orders"] for q in data) == len(orders)
        assert sum(q["total_orders"] for q in data) < len(client.get("/api/orders").json())

    def test_quarterly_by_quarter_filter(self, client):
        """Test that a quarter filter returns only that quarter."""
        data = client.get("/api/reports/quarterly?month=Q2-2025").json()
        assert [q["quarter"] for q in data] == ["Q2-2025"]

    def test_quarterly_all_filter_is_ignored(self, client):
        """Test that 'all' values behave like no filter."""
        unfiltered = client.get("/api/reports/quarterly").json()
        data = client.get("/api/reports/quarterly?warehouse=all&category=all&status=all&month=all").json()
        assert data == unfiltered


class TestMonthlyTrends:
    """Test suite for GET /api/reports/monthly-trends."""

    def test_get_monthly_trends(self, client):
        """Test getting monthly trends returns the expected structure."""
        response = client.get("/api/reports/monthly-trends")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0
        for m in data:
            for field in ["month", "order_count", "revenue", "delivered_count"]:
                assert field in m
            assert m["delivered_count"] <= m["order_count"]

    def test_monthly_trends_sorted_by_month(self, client):
        """Test that months come back in chronological order."""
        months = [m["month"] for m in client.get("/api/reports/monthly-trends").json()]
        assert months == sorted(months)

    def test_monthly_trends_by_month_filter(self, client):
        """Test that a month filter returns only that month."""
        data = client.get("/api/reports/monthly-trends?month=2025-01").json()
        assert [m["month"] for m in data] == ["2025-01"]

    def test_monthly_trends_by_warehouse(self, client):
        """Test that the warehouse filter matches the orders endpoint."""
        orders = client.get("/api/orders?warehouse=San Francisco").json()
        data = client.get("/api/reports/monthly-trends?warehouse=San Francisco").json()

        assert sum(m["order_count"] for m in data) == len(orders)
        assert abs(sum(m["revenue"] for m in data) - sum(o["total_value"] for o in orders)) < 0.01

    def test_monthly_trends_multiple_filters(self, client):
        """Test combined filters match the orders endpoint."""
        query = "warehouse=London&status=Shipped&month=Q1-2025"
        orders = client.get(f"/api/orders?{query}").json()
        data = client.get(f"/api/reports/monthly-trends?{query}").json()

        assert sum(m["order_count"] for m in data) == len(orders)
        for m in data:
            assert m["month"] in ["2025-01", "2025-02", "2025-03"]

    def test_monthly_trends_no_matches(self, client):
        """Test that a filter with no matching orders returns an empty list."""
        response = client.get("/api/reports/monthly-trends?warehouse=Nowhere")
        assert response.status_code == 200
        assert response.json() == []
