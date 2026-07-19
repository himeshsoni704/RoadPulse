import sys
import app as main_app
with main_app.app.test_client() as client:
    resp = client.get('/api/incidents')
    print(resp.json)
