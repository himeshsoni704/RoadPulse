"""Main Flask application for RoadPulse AI."""

import os
import json
from datetime import datetime
from flask import (
    Flask, request, jsonify, render_template_string,
    redirect, url_for, session, g
)
from werkzeug.exceptions import BadRequest
from dotenv import load_dotenv

load_dotenv()

from app import create_app
from app.db import get_db, execute_db, query_db, init_db
from app.services.gemini_service import classify_image, generate_report_summary
from app.utils.duplicate import find_duplicate
from app.utils.scoring import compute_confidence, get_severity_ordinal, get_severity_color
from app.utils.routing_rules import get_routing_rule
from app.utils.utils import (
    save_uploaded_image, generate_device_id, validate_device_id,
    truncate_string, format_timestamp
)

# ── New feature modules ──────────────────────────────────────────────────────
from app.routes.community_validation import validation_bp
from app.routes.dashboard import dashboard_bp
from app.routes.smart_route import smart_route_bp
from app.integrations.emergency_call import emergency_bp, trigger_emergency_call
from app.utils.xai import explain_confidence, combine_with_gemini_reason
from app.utils.knowledge_db import start_scheduler


# Create Flask app
app = create_app()

# Register new Blueprints
app.register_blueprint(validation_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(smart_route_bp)
app.register_blueprint(emergency_bp)


# ============================================================================
# SETUP & INITIALIZATION
# ============================================================================

@app.before_request
def before_request():
    """Initialize request context."""
    g.upload_folder = os.path.join(os.getcwd(), 'uploads')
    if not os.path.exists(g.upload_folder):
        os.makedirs(g.upload_folder)


# ============================================================================
# API ROUTES
# ============================================================================

@app.route('/api/report', methods=['POST'])
def api_report():
    """Submit a new road incident report with image.
    
    Expected multipart form data:
    - image: image file (required)
    - lat: latitude (required)
    - lon: longitude (required)
    - gps_accuracy: GPS accuracy in meters (optional, default 25.0)
    - note: user note (optional)
    - device_id: device identifier (optional, generated if not provided)
    
    Returns:
        JSON: {
            'success': bool,
            'incident_id': int (if success),
            'error': str (if not success),
            'classification': dict,
            'confidence': float,
            'is_duplicate': bool
        }
    """
    try:
        # Validate request format
        if 'image' not in request.files:
            return jsonify({
                'success': False,
                'error': 'No image file provided'
            }), 400
        
        # Extract form fields
        image_file = request.files['image']
        
        try:
            latitude = float(request.form.get('lat', 0))
            longitude = float(request.form.get('lon', 0))
        except (ValueError, TypeError):
            return jsonify({
                'success': False,
                'error': 'Invalid latitude or longitude'
            }), 400
        
        gps_accuracy = request.form.get('gps_accuracy', '25.0')
        try:
            gps_accuracy = float(gps_accuracy)
        except (ValueError, TypeError):
            gps_accuracy = 25.0
        
        note = request.form.get('note', '').strip()
        device_id = request.form.get('device_id', '').strip()
        
        # Generate or validate device_id
        if not device_id:
            device_id = generate_device_id()
        elif not validate_device_id(device_id):
            return jsonify({
                'success': False,
                'error': 'Invalid device_id format'
            }), 400
        
        # Save uploaded image
        image_filename, image_path = save_uploaded_image(
            image_file,
            g.upload_folder
        )
        
        # Classify image using Gemini
        try:
            classification, raw_response = classify_image(image_path, note)
        except Exception as e:
            # Still record the incident even if classification fails
            classification = {
                'incident_type': 'other',
                'severity_level': 'low',
                'confidence_score': 0.2,
                'reason': f'Classification failed: {str(e)}'
            }
            raw_response = str(e)
        
        incident_type = classification.get('incident_type', 'other')
        severity_level = classification.get('severity_level', 'low')
        gemini_confidence = classification.get('confidence_score', 0.0)
        
        # Check for duplicates
        db = get_db()
        existing = query_db(
            'SELECT id, latitude, longitude, incident_type FROM incidents WHERE is_duplicate = 0'
        )
        
        duplicate_info = find_duplicate(
            latitude, longitude, incident_type,
            [dict(r) for r in existing]
        )
        
        is_duplicate = duplicate_info is not None
        
        # Compute final confidence (now passes device_id for trust-score integration)
        final_confidence = compute_confidence(
            gemini_confidence,
            gps_accuracy,
            is_duplicate,
            device_id=device_id,
        )

        # Build features dict for SHAP explanation (mirrors scoring.py feature order)
        from app.utils.scoring import encode_incident_type as _enc
        from app.utils.trust_score import get_trust_score as _trust
        _conf_features = {
            "base_score": float(max(0.0, min(1.0, gemini_confidence))),
            "gps_accuracy_factor": max(0.5, min(1.0, 100.0 / max(gps_accuracy, 1.0))),
            "duplicate_factor": 0.7 if is_duplicate else 1.0,
            "device_trust_score": _trust(device_id),
            "hour_of_day": datetime.utcnow().hour,
            "image_validation_passed": 1.0,
            "incident_type_code": _enc(incident_type),
        }
        _shap_result = explain_confidence(_conf_features)
        _gemini_reason = classification.get('reason', '')
        _explanation = combine_with_gemini_reason(_shap_result, _gemini_reason)
        
        # Register device if new
        device_check = query_db(
            'SELECT id FROM devices WHERE device_id = ?',
            (device_id,),
            one=True
        )
        
        if not device_check:
            execute_db(
                'INSERT INTO devices (device_id, device_name, last_seen, total_reports, is_active) '
                'VALUES (?, ?, ?, ?, ?)',
                (device_id, f'Device {device_id[:8]}', datetime.utcnow().isoformat(), 1, 1)
            )
        else:
            execute_db(
                'UPDATE devices SET last_seen = ?, total_reports = total_reports + 1 '
                'WHERE device_id = ?',
                (datetime.utcnow().isoformat(), device_id)
            )
        
        # Insert incident into database
        incident_id = execute_db(
            'INSERT INTO incidents '
            '(device_id, latitude, longitude, gps_accuracy, incident_type, severity_level, '
            'confidence_score, notes, image_filename, raw_gemini_response, is_duplicate) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (
                device_id, latitude, longitude, gps_accuracy,
                incident_type, severity_level, final_confidence,
                note, image_filename, raw_response, 1 if is_duplicate else 0
            )
        )
        
        # If duplicate, link to original
        if duplicate_info:
            original_id, dist_km, dist_m = duplicate_info
            execute_db(
                'UPDATE incidents SET duplicate_of_id = ? WHERE id = ?',
                (original_id, incident_id)
            )
        
        # Fire emergency call if high-severity + high-confidence
        # Wrap so Twilio failures never block incident submission
        location_desc = note or f"{latitude:.4f},{longitude:.4f}"
        try:
            trigger_emergency_call(incident_id, incident_type, location_desc, final_confidence)
        except Exception as e:
            print(f"[emergency_call] Failed to trigger: {e}")

        return jsonify({
            'success': True,
            'incident_id': incident_id,
            'classification': classification,
            'confidence': final_confidence,
            'is_duplicate': is_duplicate,
            'device_id': device_id,
            'explanation': _explanation,
        }), 201
    
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Server error: {str(e)}'
        }), 500


@app.route('/api/incidents', methods=['GET'])
def api_incidents():
    """Fetch incident list with optional filtering.
    
    Query parameters:
    - limit: max results (default 100)
    - offset: pagination offset (default 0)
    - type: filter by incident type
    - severity: filter by severity level
    - include_duplicates: include flagged duplicates (default false)
    
    Returns:
        JSON: {
            'success': bool,
            'incidents': [list of incident dicts],
            'total': int,
            'count': int
        }
    """
    try:
        limit = request.args.get('limit', 100, type=int)
        offset = request.args.get('offset', 0, type=int)
        incident_type = request.args.get('type', '', type=str).strip()
        severity = request.args.get('severity', '', type=str).strip()
        include_dups = request.args.get('include_duplicates', 'false', type=str).lower() == 'true'
        
        # Build query
        base_query = 'SELECT * FROM incidents WHERE 1=1'
        count_query = 'SELECT COUNT(*) as total FROM incidents WHERE 1=1'
        params = []
        
        if not include_dups:
            base_query += ' AND is_duplicate = 0'
            count_query += ' AND is_duplicate = 0'
        
        if incident_type:
            base_query += ' AND incident_type = ?'
            count_query += ' AND incident_type = ?'
            params.append(incident_type)
        
        if severity:
            base_query += ' AND severity_level = ?'
            count_query += ' AND severity_level = ?'
            params.append(severity)
        
        # Get total count
        total_result = query_db(count_query, params, one=True)
        total_count = dict(total_result)['total'] if total_result else 0
        
        # Fetch paginated results, sorted by date descending
        base_query += ' ORDER BY created_at DESC LIMIT ? OFFSET ?'
        params.extend([limit, offset])
        
        rows = query_db(base_query, params)
        
        incidents = []
        for row in rows:
            incident_dict = dict(row)
            # Format for JSON response
            incident_dict['routing_rule'] = get_routing_rule(incident_dict['incident_type'])
            incident_dict['severity_color'] = get_severity_color(incident_dict['severity_level'])
            incidents.append(incident_dict)
        
        return jsonify({
            'success': True,
            'incidents': incidents,
            'total': total_count,
            'count': len(incidents)
        }), 200
    
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Server error: {str(e)}'
        }), 500


@app.route('/api/stats', methods=['GET'])
def api_stats():
    """Fetch aggregated statistics about incidents.
    
    Returns:
        JSON: {
            'success': bool,
            'stats': {
                'total_incidents': int,
                'total_devices': int,
                'incidents_by_type': dict,
                'incidents_by_severity': dict,
                'average_confidence': float,
                'duplicate_count': int
            }
        }
    """
    try:
        db = get_db()
        
        # Total incidents (non-duplicates)
        total_result = query_db(
            'SELECT COUNT(*) as count FROM incidents WHERE is_duplicate = 0',
            one=True
        )
        total_incidents = dict(total_result)['count'] if total_result else 0
        
        # Total active devices
        devices_result = query_db(
            'SELECT COUNT(*) as count FROM devices WHERE is_active = 1',
            one=True
        )
        total_devices = dict(devices_result)['count'] if devices_result else 0
        
        # Incidents by type
        type_results = query_db(
            'SELECT incident_type, COUNT(*) as count FROM incidents '
            'WHERE is_duplicate = 0 GROUP BY incident_type'
        )
        incidents_by_type = {
            dict(r)['incident_type']: dict(r)['count'] for r in type_results
        }
        
        # Incidents by severity
        severity_results = query_db(
            'SELECT severity_level, COUNT(*) as count FROM incidents '
            'WHERE is_duplicate = 0 GROUP BY severity_level'
        )
        incidents_by_severity = {
            dict(r)['severity_level']: dict(r)['count'] for r in severity_results
        }
        
        # Average confidence score
        confidence_result = query_db(
            'SELECT AVG(confidence_score) as avg_confidence FROM incidents '
            'WHERE is_duplicate = 0',
            one=True
        )
        average_confidence = (
            dict(confidence_result)['avg_confidence'] if confidence_result else 0.0
        )
        
        # Duplicate count
        dup_result = query_db(
            'SELECT COUNT(*) as count FROM incidents WHERE is_duplicate = 1',
            one=True
        )
        duplicate_count = dict(dup_result)['count'] if dup_result else 0
        
        return jsonify({
            'success': True,
            'stats': {
                'total_incidents': total_incidents,
                'total_devices': total_devices,
                'incidents_by_type': incidents_by_type,
                'incidents_by_severity': incidents_by_severity,
                'average_confidence': round(average_confidence, 3) if average_confidence else 0.0,
                'duplicate_count': duplicate_count
            }
        }), 200
    
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Server error: {str(e)}'
        }), 500


# ============================================================================
# STATIC/UI ROUTES
# ============================================================================

@app.route('/', methods=['GET'])
def index():
    """Root route: serve a placeholder homepage.
    
    Returns:
        HTML: Basic page indicating API is running.
    """
    html = '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>RoadPulse AI</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body {
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
                max-width: 800px;
                margin: 0 auto;
                padding: 20px;
                background: #f5f5f5;
            }
            h1 { color: #2c3e50; }
            .section { background: white; padding: 20px; margin: 20px 0; border-radius: 8px; }
            .api-link { color: #3498db; text-decoration: none; }
            code { background: #ecf0f1; padding: 2px 6px; border-radius: 3px; font-family: monospace; }
        </style>
    </head>
    <body>
        <h1>🚗 RoadPulse AI</h1>
        <div class="section">
            <h2>One-Day Hackathon Implementation</h2>
            <p>Smart city road incident reporting with Gemini AI classification.</p>
        </div>
        
        <div class="section">
            <h2>API Endpoints</h2>
            <ul>
                <li><code>POST /api/report</code> - Submit incident report with image</li>
                <li><code>GET /api/incidents</code> - List reported incidents</li>
                <li><code>GET /api/stats</code> - View aggregated statistics</li>
                <li><code>GET /admin</code> - Admin dashboard</li>
            </ul>
        </div>
        
        <div class="section">
            <h2>Quick Test</h2>
            <p>Check the <a href="/admin" class="api-link">admin dashboard</a> to view incidents and statistics.</p>
        </div>
        
        <div class="section">
            <p style="color: #666; font-size: 12px;">
                RoadPulse AI © 2024 | 
                <a href="https://github.com" class="api-link">GitHub</a>
            </p>
        </div>
    </body>
    </html>
    '''
    return html, 200


@app.route('/admin', methods=['GET'])
def admin():
    """Admin dashboard: display incidents and statistics.
    
    Returns:
        HTML: Admin page with incident table and stats.
    """
    try:
        # Fetch data for display
        incidents = query_db(
            'SELECT * FROM incidents WHERE is_duplicate = 0 ORDER BY created_at DESC LIMIT 50'
        )
        stats_response = api_stats()
        stats_data = json.loads(stats_response[0])['stats'] if isinstance(stats_response, tuple) else {}
        
        # Build incident rows HTML
        incident_rows = []
        for row in incidents:
            r = dict(row)
            incident_rows.append(f'''
            <tr>
                <td>{r['id']}</td>
                <td>{r['incident_type']}</td>
                <td>{r['severity_level']}</td>
                <td>{r['confidence_score']:.2f}</td>
                <td>{r['latitude']:.4f}, {r['longitude']:.4f}</td>
                <td>{r['created_at'][:19]}</td>
            </tr>
            ''')
        
        incident_table = ''.join(incident_rows) if incident_rows else '<tr><td colspan="6">No incidents yet</td></tr>'
        
        # Build stats display
        types_html = ''.join([
            f'<li>{t}: {c}</li>'
            for t, c in stats_data.get('incidents_by_type', {}).items()
        ])
        
        severities_html = ''.join([
            f'<li>{s}: {c}</li>'
            for s, c in stats_data.get('incidents_by_severity', {}).items()
        ])
        
        html = f'''
        <!DOCTYPE html>
        <html>
        <head>
            <title>RoadPulse Admin</title>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
                    margin: 0;
                    padding: 20px;
                    background: #f5f5f5;
                }}
                .container {{ max-width: 1200px; margin: 0 auto; }}
                h1 {{ color: #2c3e50; margin-top: 0; }}
                .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 20px; }}
                .stat-card {{
                    background: white;
                    padding: 20px;
                    border-radius: 8px;
                    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                }}
                .stat-value {{ font-size: 32px; font-weight: bold; color: #3498db; }}
                .stat-label {{ color: #7f8c8d; font-size: 12px; margin-top: 5px; }}
                .incidents {{
                    background: white;
                    padding: 20px;
                    margin-top: 30px;
                    border-radius: 8px;
                    overflow-x: auto;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                    font-size: 13px;
                }}
                th {{
                    background: #ecf0f1;
                    padding: 12px;
                    text-align: left;
                    font-weight: 600;
                }}
                td {{
                    padding: 12px;
                    border-bottom: 1px solid #ecf0f1;
                }}
                .severity-low {{ color: #f39c12; }}
                .severity-medium {{ color: #e67e22; }}
                .severity-high {{ color: #e74c3c; }}
                .severity-critical {{ color: #c0392b; font-weight: bold; }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>🚗 RoadPulse Admin Dashboard</h1>
                
                <div class="stats">
                    <div class="stat-card">
                        <div class="stat-value">{stats_data.get('total_incidents', 0)}</div>
                        <div class="stat-label">Total Incidents</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">{stats_data.get('total_devices', 0)}</div>
                        <div class="stat-label">Active Devices</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">{stats_data.get('average_confidence', 0):.2f}</div>
                        <div class="stat-label">Avg Confidence</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">{stats_data.get('duplicate_count', 0)}</div>
                        <div class="stat-label">Duplicates Detected</div>
                    </div>
                </div>
                
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-top: 30px;">
                    <div class="incidents">
                        <h3>By Type</h3>
                        <ul style="list-style: none; padding: 0;">
                            {types_html or '<li>No data</li>'}
                        </ul>
                    </div>
                    <div class="incidents">
                        <h3>By Severity</h3>
                        <ul style="list-style: none; padding: 0;">
                            {severities_html or '<li>No data</li>'}
                        </ul>
                    </div>
                </div>
                
                <div class="incidents">
                    <h2>Recent Incidents (Last 50)</h2>
                    <table>
                        <thead>
                            <tr>
                                <th>ID</th>
                                <th>Type</th>
                                <th>Severity</th>
                                <th>Confidence</th>
                                <th>Location</th>
                                <th>Date</th>
                            </tr>
                        </thead>
                        <tbody>
                            {incident_table}
                        </tbody>
                    </table>
                </div>
            </div>
        </body>
        </html>
        '''
        return html, 200
    
    except Exception as e:
        return f'<html><body><h1>Error</h1><p>{str(e)}</p></body></html>', 500


# ============================================================================
# ERROR HANDLERS
# ============================================================================

@app.errorhandler(404)
def not_found(e):
    """Handle 404 errors."""
    return jsonify({
        'success': False,
        'error': 'Endpoint not found'
    }), 404


@app.errorhandler(500)
def server_error(e):
    """Handle 500 errors."""
    return jsonify({
        'success': False,
        'error': 'Internal server error'
    }), 500


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

if __name__ == '__main__':
    # Initialize database if needed
    with app.app_context():
        try:
            init_db(app)
            print('✓ Database initialized')
        except Exception as e:
            print(f'Note: {e}')

        # Apply schema additions (idempotent for CREATE TABLE / CREATE VIEW;
        # ALTER TABLE statements will error if columns already exist -- safe to ignore)
        try:
            schema_updates_path = os.path.join('migrations', 'schema_updates.sql')
            if os.path.exists(schema_updates_path):
                with open(schema_updates_path, 'r') as f:
                    updates_sql = f.read()
                db = get_db()
                for statement in updates_sql.split(';'):
                    stmt = statement.strip()
                    if stmt:
                        try:
                            db.execute(stmt)
                        except Exception:
                            pass  # Column/table already exists -- safe to skip
                db.commit()
                print('✓ Schema updates applied')
        except Exception as e:
            print(f'Note (schema_updates): {e}')

        # Start scheduled summary generation (requires apscheduler)
        start_scheduler()

        # Load Instagram login session (sessions.json) automatically on startup
        try:
            from app.integrations.instagram_bot import ensure_instagram_session
            ensure_instagram_session()
        except Exception as e:
            print(f"[instagram] Session load skipped: {e}")
    
    # Run the app
    host = os.getenv('HOST', '0.0.0.0')
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('FLASK_DEBUG', 'True').lower() == 'true'
    
    print(f'🚀 Starting RoadPulse AI on {host}:{port}')
    app.run(host=host, port=port, debug=debug)
