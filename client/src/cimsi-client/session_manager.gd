class_name Session

extends Node

# URL segun donde tengas desplegado tokenManager:
# - Cluster Raspberry Pi por VPN via NGINX (load-manager-1): "ws://100.103.158.48/tokens"
# - Cluster Raspberry Pi en LAN local via NGINX: "ws://192.168.1.13/tokens"
# - Local via NGINX (si nginx-local.conf tiene location = /tokens): "ws://127.0.0.1:8081/tokens"
# - Local directo (python server.py o docker run -p 8765:8765): "ws://127.0.0.1:8765"
@export var tk_manager_url : String = "ws://100.103.158.48/tokens"
# 10s porque bcrypt (rounds=12) en tokenManager puede tardar varios segundos en Raspberry Pi
@export var timeout_seg : float = 10.0

var token : String = ""
var user_name : String = ""
var player_id : int = -1
var last_error : String = ""


func _state_name(state : int) -> String:
	match state:
		WebSocketPeer.STATE_CONNECTING:
			return "CONNECTING"
		WebSocketPeer.STATE_OPEN:
			return "OPEN"
		WebSocketPeer.STATE_CLOSING:
			return "CLOSING"
		WebSocketPeer.STATE_CLOSED:
			return "CLOSED"
		_:
			return str(state)


# tokenManager usa 1 peticion -> 1 respuesta -> cierre de conexion (espera 1s al cierre del cliente).
# Cada accion abre un WebSocketPeer nuevo, envia un unico JSON con ACTION y lee la respuesta.
func _enviar_peticion(message : Dictionary, permitir_cierre_sin_respuesta : bool = false) -> Dictionary:
	var socket := WebSocketPeer.new()
	print("[TokenManager] Conectando a: " + tk_manager_url)
	var err := socket.connect_to_url(tk_manager_url)
	if err != OK:
		last_error = "Error iniciando conexion a " + tk_manager_url + " (err=" + str(err) + ")"
		print("[TokenManager] " + last_error)
		return {"TYPE": "ERROR", "MESSAGE": last_error}

	var inicio_ms := Time.get_ticks_msec()
	var timeout_ms := int(timeout_seg * 1000.0)
	var enviado := false
	var ultimo_estado := -1

	while (Time.get_ticks_msec() - inicio_ms) < timeout_ms:
		socket.poll()
		var state := socket.get_ready_state()

		if state != ultimo_estado:
			print("[TokenManager] Estado WebSocket: " + _state_name(state))
			ultimo_estado = state

		# Leer primero si ya llego un paquete (incluso si el servidor ya paso a CLOSING/CLOSED)
		if socket.get_available_packet_count() > 0:
			var text_data := socket.get_packet().get_string_from_utf8()
			socket.close(1000, "OK")
			socket.poll()
			var parsed = JSON.parse_string(text_data)
			if parsed is Dictionary:
				return parsed
			last_error = "Respuesta JSON invalida desde TokenManager: " + text_data
			print("[TokenManager] " + last_error)
			return {"TYPE": "ERROR", "MESSAGE": last_error}

		if state == WebSocketPeer.STATE_OPEN:
			if not enviado:
				var payload := JSON.stringify(message)
				var send_err := socket.send_text(payload)
				if send_err != OK:
					last_error = "Error enviando mensaje a TokenManager (err=" + str(send_err) + ")"
					print("[TokenManager] " + last_error)
					socket.close(1000, "Send error")
					socket.poll()
					return {"TYPE": "ERROR", "MESSAGE": last_error}
				enviado = true

		elif state == WebSocketPeer.STATE_CLOSED:
			var code := socket.get_close_code()
			var reason := socket.get_close_reason()
			if enviado and permitir_cierre_sin_respuesta:
				return {"TYPE": "sistema", "MESSAGE": "Sesion cerrada"}
			if not enviado:
				last_error = "No se pudo abrir WebSocket con " + tk_manager_url + " (code=" + str(code) + ", reason='" + reason + "'). Revisa IP/puerto/NGINX."
			else:
				last_error = "TokenManager cerro la conexion sin responder (code=" + str(code) + ", reason='" + reason + "')"
			print("[TokenManager] " + last_error)
			return {"TYPE": "ERROR", "MESSAGE": last_error}

		await get_tree().process_frame

	socket.close(1000, "Timeout")
	socket.poll()
	last_error = "Timeout (" + str(timeout_seg) + "s) en estado " + _state_name(ultimo_estado) + " conectando a " + tk_manager_url
	push_warning("[TokenManager] " + last_error)
	return {"TYPE": "ERROR", "MESSAGE": last_error}


func _handle_server_message(data : Dictionary) -> Array:
	match str(data.get("TYPE", "")):
		"sesion_valida", "token_renovado":
			user_name = str(data.get("NAME", user_name))
			token = str(data.get("TOKEN", token))
			if data.has("ID"):
				player_id = int(data.get("ID"))
			last_error = ""
			return [true, str(data.get("MESSAGE", "Sesion iniciada"))]
		"registro":
			user_name = str(data.get("NAME", user_name))
			token = str(data.get("TOKEN", token))
			if data.has("ID"):
				player_id = int(data.get("ID"))
			last_error = ""
			return [true, "Registro completado con exito"]
		"token_valido":
			var valid := bool(data.get("VALID", false))
			if valid:
				user_name = str(data.get("NAME", user_name))
				last_error = ""
			return [valid, user_name]
		"sistema":
			last_error = ""
			return [true, str(data.get("MESSAGE", "OK"))]
		"ERROR":
			last_error = str(data.get("MESSAGE", "Error en TokenManager"))
			return [false, last_error]
		_:
			last_error = "Respuesta desconocida de TokenManager"
			return [false, last_error]


func login(username : String, password : String) -> bool:
	var message : Dictionary = {
		"ACTION": "iniciar_sesion",
		"NAME": username,
		"PASSWORD": password
	}
	var data := await _enviar_peticion(message)
	var resultado := _handle_server_message(data)
	print(resultado[1])
	return bool(resultado[0])


func signin(username : String, password : String, email : String) -> bool:
	var message : Dictionary = {
		"ACTION": "registro",
		"NAME": username,
		"PASSWORD": password,
		"EMAIL": email
	}
	var data := await _enviar_peticion(message)
	var resultado := _handle_server_message(data)
	print(resultado[1])
	return bool(resultado[0])


func jugar() -> bool:
	if token == "":
		return false
	var message : Dictionary = {
		"ACTION": "jugar",
		"TOKEN": token
	}
	var data := await _enviar_peticion(message)
	var resultado := _handle_server_message(data)
	print(resultado[1])
	return bool(resultado[0])


func logout() -> void:
	if token != "":
		var message : Dictionary = {
			"ACTION": "cerrar_sesion",
			"TOKEN": token
		}
		# En tokenManager, si el token ya habia caducado, cerrar_sesion cierra el socket sin enviar JSON
		await _enviar_peticion(message, true)
	token = ""
	user_name = ""
	player_id = -1


func check_session() -> Array[Variant]:
	if token == "":
		return [false, ""]
	var message : Dictionary = {
		"ACTION": "validar_token",
		"TOKEN": token
	}
	var data := await _enviar_peticion(message)
	var resultado := _handle_server_message(data)
	if bool(resultado[0]):
		return [true, user_name]
	token = ""
	user_name = ""
	player_id = -1
	return [false, ""]
