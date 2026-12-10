extends Node

# URL del servidor de juego por VPN (NGINX en load-manager-1)
# Para pruebas en local: "ws://127.0.0.1:8081"
@export var server_url : String = "ws://100.103.158.48"

signal world_changed(world_name: String, server_id: String)
signal switching_server(target_world: String, target_server_id: String, target_url: String)
signal world_change_error(code: String, message: String)

var player_scene : PackedScene = preload("res://player.tscn")

var socket := WebSocketPeer.new()

var base_origin : String = ""
var current_url : String = ""
var current_world : String = ""
var current_server_id : String = ""
var is_switching : bool = false
var _abort_packet_loop : bool = false

var my_player_id : String = ""
var my_player_node : Node2D = null
var last_sent_position : Vector2 = Vector2.INF

var gameManager : GameManager = null

const TICKS_PER_SECOND: int = 20
const TICK_TIME: float = 1.0 / TICKS_PER_SECOND

var time_accumulator: float = 0.0
var first_msg: bool = true


func _ready() -> void:
	set_process(false)
	base_origin = _extract_origin(server_url)


func _extract_origin(url: String) -> String:
	var scheme_idx := url.find("://")
	if scheme_idx == -1:
		return url.trim_suffix("/")
	var path_idx := url.find("/", scheme_idx + 3)
	if path_idx == -1:
		return url
	return url.substr(0, path_idx)


func _resolve_target_url(target_url: String, target_path: String) -> String:
	var clean_url := target_url.strip_edges()
	if clean_url != "":
		return clean_url
	var clean_path := target_path.strip_edges()
	if clean_path != "":
		if not clean_path.begins_with("/"):
			clean_path = "/" + clean_path
		if base_origin == "":
			base_origin = _extract_origin(server_url)
		return base_origin + clean_path
	return server_url


func is_socket_open() -> bool:
	return socket != null and socket.get_ready_state() == WebSocketPeer.STATE_OPEN


func connection(target_url: String = "") -> void:
	var url_to_use := target_url.strip_edges()
	if url_to_use == "":
		url_to_use = server_url

	if base_origin == "":
		base_origin = _extract_origin(server_url)

	if socket != null and socket.get_ready_state() in [WebSocketPeer.STATE_OPEN, WebSocketPeer.STATE_CONNECTING]:
		socket.close(1000, "Reconectando")
		socket.poll()

	if gameManager != null:
		gameManager.clear_players()

	my_player_id = ""
	my_player_node = null
	last_sent_position = Vector2.INF
	time_accumulator = 0.0
	first_msg = true
	current_url = url_to_use
	socket = WebSocketPeer.new()

	print("Conectandose a " + current_url)
	var err := socket.connect_to_url(current_url)
	if err != OK:
		print("No se ha podido conectar (" + str(err) + ")")
		is_switching = false
		set_process(false)
		world_change_error.emit("CONNECTION_FAILED", "No se pudo conectar a " + current_url)
		return

	set_process(true)


func disconnect_from_server() -> void:
	is_switching = false
	_abort_packet_loop = false
	if socket != null and socket.get_ready_state() in [WebSocketPeer.STATE_OPEN, WebSocketPeer.STATE_CONNECTING]:
		socket.close(1000, "Desconexion del cliente")
		socket.poll()
	if gameManager != null:
		gameManager.clear_players()
		gameManager.clear_map()
	my_player_id = ""
	my_player_node = null
	current_world = ""
	current_server_id = ""
	last_sent_position = Vector2.INF
	first_msg = true
	set_process(false)


func _process(delta: float) -> void:
	time_accumulator += delta
	socket.poll()

	var state := socket.get_ready_state()

	if state == WebSocketPeer.STATE_OPEN:
		if first_msg:
			print("Mandando conexion de inicio a " + current_url)
			var message : Dictionary = {
				"TYPE": "CONNECTION_INFO",
				"TOKEN": SessionManager.token
			}
			socket.send_text(JSON.stringify(message))
			first_msg = false

		if time_accumulator >= TICK_TIME:
			time_accumulator -= TICK_TIME
			_on_tick()

		while socket.get_available_packet_count() > 0:
			var packet := socket.get_packet()
			var text_data := packet.get_string_from_utf8()
			_handle_server_message(text_data)
			if _abort_packet_loop:
				_abort_packet_loop = false
				return

	elif state == WebSocketPeer.STATE_CLOSING:
		pass

	elif state == WebSocketPeer.STATE_CLOSED:
		var code := socket.get_close_code()
		var reason := socket.get_close_reason()
		print("Conexion cerrada (" + str(code) + ": " + reason + " )")
		is_switching = false
		set_process(false)


func _handle_server_message(json_string : String) -> void:
	var data = JSON.parse_string(json_string)

	if data == null or not (data is Dictionary):
		print("Error parseando")
		return

	match str(data.get("TYPE", "")):
		"INIT":
			is_switching = false
			my_player_id = str(data.get("ID", ""))
			current_world = str(data.get("WORLD", "mapa1"))
			current_server_id = str(data.get("SERVER_ID", ""))
			print("[" + my_player_id.substr(0, 6) + "] Conectado a mapa='" + current_world + "' sala='" + current_server_id + "'")
			if gameManager != null:
				gameManager.clear_players()
				gameManager.load_map(current_world, current_server_id)
				my_player_node = gameManager.add_player(data, true)
				if my_player_node != null:
					last_sent_position = my_player_node.position
			world_changed.emit(current_world, current_server_id)

		"PLAYER_RESET":
			var remote_id := str(data.get("ID", ""))
			if remote_id == my_player_id:
				return
			print("[" + my_player_id.substr(0, 6) + "] Jugador conectado con id: " + remote_id)
			if gameManager != null:
				gameManager.add_player(data, false)

		"PLAYER_MOVED":
			if gameManager != null:
				gameManager.player_moved(data)

		"DISCONNECT":
			var disconnected_id := str(data.get("ID", ""))
			print("[" + my_player_id.substr(0, 6) + "] Jugador desconectado con ID: " + disconnected_id)
			if gameManager != null:
				gameManager.remove_player(disconnected_id)

		"SWITCH_SERVER":
			var target_world := str(data.get("WORLD", ""))
			var target_server_id := str(data.get("SERVER_ID", ""))
			var next_url := _resolve_target_url(
				str(data.get("SERVER_URL", "")),
				str(data.get("SERVER_PATH", ""))
			)
			print("Cambiando a mapa='" + target_world + "' sala='" + target_server_id + "' url='" + next_url + "'")
			is_switching = true
			_abort_packet_loop = true
			switching_server.emit(target_world, target_server_id, next_url)
			connection(next_url)

		"CHANGE_WORLD_ERROR":
			is_switching = false
			var code := str(data.get("CODE", "ERROR"))
			var msg := str(data.get("MESSAGE", "No se pudo cambiar de mapa"))
			print("Error cambiando de mapa [" + code + "]: " + msg)
			world_change_error.emit(code, msg)


func _on_tick() -> void:
	if my_player_node != null and is_instance_valid(my_player_node):
		if my_player_node.position != last_sent_position:
			last_sent_position = my_player_node.position
			player_move(my_player_node.position)


func player_move(pos: Vector2) -> void:
	if not is_socket_open():
		return
	var message : Dictionary = {
		"TYPE": "PLAYER_MOVE",
		"X": pos.x,
		"Y": pos.y
	}
	socket.send_text(JSON.stringify(message))


func change_world(nw: String) -> void:
	if not is_socket_open() or is_switching:
		return
	var clean_world := nw.strip_edges()
	if clean_world == "":
		return
	var message : Dictionary = {
		"TYPE": "CHANGE_WORLD",
		"WORLD": clean_world
	}
	socket.send_text(JSON.stringify(message))
