import os
from datetime import datetime, timezone
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit
from werkzeug.utils import secure_filename
import json

app = Flask(__name__)
app.config['SECRET_KEY'] = 'gameshow2026'
app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'uploads')
app.config['DATA_DIR'] = os.path.join(app.root_path, 'data')
app.config['LOOK_STATE_FILE'] = os.path.join(app.config['DATA_DIR'], 'visual_look.json')
app.config['LOOK_SAVE_LOG'] = os.path.join(app.config['DATA_DIR'], 'visual_look.log')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['DATA_DIR'], exist_ok=True)

socketio = SocketIO(app, cors_allowed_origins="*")

# Flask's Jinja2 doesn't have enumerate by default
app.jinja_env.globals.update(enumerate=enumerate)

# 5 emoji states per pod
EMOJIS = ['😁', '😊', '😐', '😟', '😭']
EMOJI_NAMES = ['very_happy', 'happy', 'neutral', 'sad', 'really_sad']

# All 8 pods start at state 0 (very happy)
pod_states = {i: 0 for i in range(1, 9)}

visual_look = {
    'happy_color': '#27ae60',
    'happy_alt_color': '#6be38f',
    'sad_color': '#e74c3c',
    'sad_alt_color': '#ff8a7f',
    'svg_color': '#15193f',
    'happy_mode': 'solid',
    'sad_mode': 'solid',
    'emoji_scale': '1.0',
    'emoji_y': '0',
    'brightness': '100',
    'saturation': '100',
    'hue': '0',
}

visual_look_meta = {
    'updated_at': None,
    'updated_by': None,
    'last_saved_fields': [],
}

def utc_now_iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def normalize_look(payload):
    look = {
        'happy_color': str(payload.get('happy_color', visual_look['happy_color'])),
        'happy_alt_color': str(payload.get('happy_alt_color', visual_look['happy_alt_color'])),
        'sad_color': str(payload.get('sad_color', visual_look['sad_color'])),
        'sad_alt_color': str(payload.get('sad_alt_color', visual_look['sad_alt_color'])),
        'svg_color': str(payload.get('svg_color', visual_look['svg_color'])),
        'happy_mode': payload.get('happy_mode', visual_look['happy_mode']),
        'sad_mode': payload.get('sad_mode', visual_look['sad_mode']),
        'emoji_scale': str(payload.get('emoji_scale', visual_look['emoji_scale'])),
        'emoji_y': str(payload.get('emoji_y', visual_look['emoji_y'])),
        'brightness': str(payload.get('brightness', visual_look['brightness'])),
        'saturation': str(payload.get('saturation', visual_look['saturation'])),
        'hue': str(payload.get('hue', visual_look['hue'])),
    }

    if look['happy_mode'] not in {'solid', 'gradient'}:
        look['happy_mode'] = visual_look['happy_mode']
    if look['sad_mode'] not in {'solid', 'gradient'}:
        look['sad_mode'] = visual_look['sad_mode']

    return look

def load_saved_look():
    if not os.path.exists(app.config['LOOK_STATE_FILE']):
        return

    try:
        with open(app.config['LOOK_STATE_FILE'], 'r', encoding='utf-8') as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return

    if isinstance(payload, dict):
        saved_look = payload.get('look', payload)
        if isinstance(saved_look, dict):
            visual_look.update(normalize_look(saved_look))
            meta = payload.get('meta', {})
            if isinstance(meta, dict):
                visual_look_meta['updated_at'] = meta.get('updated_at')
                visual_look_meta['updated_by'] = meta.get('updated_by')
                visual_look_meta['last_saved_fields'] = meta.get('last_saved_fields', [])

def persist_saved_look(updated_by=None):
    payload = {
        'look': visual_look,
        'meta': {
            'updated_at': visual_look_meta['updated_at'],
            'updated_by': updated_by,
            'last_saved_fields': visual_look_meta['last_saved_fields'],
        },
    }

    tmp_path = app.config['LOOK_STATE_FILE'] + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
    os.replace(tmp_path, app.config['LOOK_STATE_FILE'])

def append_save_log(client_addr, changed_fields, before, after):
    timestamp = visual_look_meta['updated_at'] or utc_now_iso()
    entry = {
        'timestamp': timestamp,
        'client': client_addr,
        'changed_fields': changed_fields,
        'before': before,
        'after': after,
    }
    with open(app.config['LOOK_SAVE_LOG'], 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + '\n')
    app.logger.info(
        "look saved at %s by %s fields=%s file=%s log=%s",
        timestamp,
        client_addr,
        ','.join(changed_fields) if changed_fields else 'none',
        app.config['LOOK_STATE_FILE'],
        app.config['LOOK_SAVE_LOG'],
    )

load_saved_look()

@app.route('/')
def index():
    return render_template('index.html', pods=pod_states, emojis=EMOJIS, look=visual_look, look_meta=visual_look_meta)

@app.route('/simulator')
def simulator():
    return render_template('simulator.html')

@app.route('/button_press', methods=['POST'])
def button_press():
    """ESP32 calls this endpoint when button is pressed"""
    data = request.json
    pod_id = int(data.get('pod_id'))
    if pod_id in pod_states:
        if pod_states[pod_id] < 4:  # max state is 4
            pod_states[pod_id] += 1
        socketio.emit('state_update', {
            'pod_id': pod_id,
            'state': pod_states[pod_id],
            'emoji': EMOJIS[pod_states[pod_id]]
        })
    return jsonify({'status': 'ok', 'pod_id': pod_id, 'state': pod_states[pod_id]})

@app.route('/override', methods=['POST'])
def override():
    """iPad manual override"""
    data = request.json
    pod_id = int(data.get('pod_id'))
    state = int(data.get('state'))
    if pod_id in pod_states and 0 <= state <= 4:
        pod_states[pod_id] = state
        socketio.emit('state_update', {
            'pod_id': pod_id,
            'state': state,
            'emoji': EMOJIS[state]
        })
    return jsonify({'status': 'ok'})

@app.route('/reset', methods=['POST'])
def reset():
    """Reset all pods to very happy"""
    for i in range(1, 9):
        pod_states[i] = 0
    socketio.emit('full_reset', {'states': pod_states, 'emojis': EMOJIS})
    return jsonify({'status': 'ok'})

@app.route('/state', methods=['GET'])
def get_state():
    return jsonify({'pods': pod_states, 'emojis': EMOJIS, 'look': visual_look, 'meta': visual_look_meta})

@app.route('/save_look', methods=['POST'])
def save_look():
    """Persist the shared visual look for all clients."""
    data = request.json or {}
    previous = dict(visual_look)
    look = normalize_look(data)
    visual_look.update(look)
    visual_look_meta['updated_at'] = utc_now_iso()
    visual_look_meta['updated_by'] = request.headers.get('X-Forwarded-For') or request.remote_addr or 'unknown'
    visual_look_meta['last_saved_fields'] = sorted([key for key in look.keys() if previous.get(key) != look[key]])

    persist_saved_look(updated_by=visual_look_meta['updated_by'])
    append_save_log(visual_look_meta['updated_by'], visual_look_meta['last_saved_fields'], previous, visual_look)
    socketio.emit('look_update', {'look': visual_look, 'meta': visual_look_meta})

    summary = {
        'status': 'ok',
        'saved_at': visual_look_meta['updated_at'],
        'saved_by': visual_look_meta['updated_by'],
        'changed_fields': visual_look_meta['last_saved_fields'],
        'state_file': app.config['LOOK_STATE_FILE'],
        'log_file': app.config['LOOK_SAVE_LOG'],
        'look': visual_look,
        'meta': visual_look_meta,
    }
    return jsonify(summary)
@app.route('/upload_emoji', methods=['POST'])
def upload_emoji():
    if 'file' not in request.files:
        return jsonify({'status': 'error', 'msg': 'No file part'})
    file = request.files['file']
    state = request.form.get('state')
    if file.filename == '' or state is None:
        return jsonify({'status': 'error', 'msg': 'No selected file or state'})
    
    filename = secure_filename(f"emoji_state_{state}.png")
    file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    socketio.emit('emoji_uploaded', {'state': int(state)})
    return jsonify({'status': 'ok'})

@app.route('/custom_emojis', methods=['GET'])
def custom_emojis():
    files = {}
    for i in range(5):
        path = os.path.join(app.config['UPLOAD_FOLDER'], f"emoji_state_{i}.png")
        if os.path.exists(path):
            timestamp = int(os.path.getmtime(path))
            files[i] = f"/static/uploads/emoji_state_{i}.png?v={timestamp}"
        else:
            files[i] = None
    return jsonify(files)
@app.route('/variations/<filename>')
def variations(filename):
    return render_template(f'variations/{filename}')

if __name__ == '__main__':
    port = int(os.environ.get('PORT', '5000'))
    debug = os.environ.get('FLASK_DEBUG', '0') == '1'
    socketio.run(app, host='0.0.0.0', port=port, debug=debug)
