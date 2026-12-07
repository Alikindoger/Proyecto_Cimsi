class_name Session

extends Node

# En local (via NGINX): "ws://127.0.0.1:8081/tokens" (o directo si publicas el puerto: "ws://127.0.0.1:8765")
# En el cluster Raspberry Pi (via NGINX en load-manager-1): "ws://192.168.1.13/tokens"
@export var tk_manager_url : String = "ws://127.0.0.1:8081/tokens"
@export var timeout_seg : float = 5.0

var token : String = ""
var user_name : String = ""
var last_error : String = ""


# tokenManager usa 1 peticion -> 1 respuesta -> cierre de conexion,
# asi que cada operacion abre un WebSocketPeer limpio y lo cierra al recibir respuesta.
func _enviar_peticion(message : Dictionary, esperar_respuesta : bool = true) -> Dictionary:
	var socket := WebSocketPeer.new()
	print("Conectandose a TokenManager: " + tk_manager_url)
	var err := socket.connect_to_url(tk_manager_url)
	if err != OK:
		last_error = "No se ha podido iniciar conexion con TokenManager (" + str(err) + ")"
		print(last_error)
		return {"TYPE": "ERROR", "MESSAGE": last_error}

	var tiempo := 0.0
	var enviado := false

	while tiempo < timeout_seg:
		socket.poll()
		var state := socket.get_ready_state()

		if state == WebSocketPeer.STATE_OPEN:
			if not enviado:
				socket.send_text(JSON.stringify(message))
				enviado = true
				if not esperar_respuesta:
					socket.poll()
					socket.close(1000, "OK")
					return {"TYPE": "OK"}

			if socket.get_available_packet_count() > 0:
				var text_data := socket.get_packet().get_string_from_utf8()
				socket.close(1000, "OK")
				var parsed = JSON.parse_string(text_data)
				if parsed is Dictionary:
					return parsed
				last_error = "Respuesta JSON invalida desde TokenManager"
				print(last_error)
				return {"TYPE": "ERROR", "MESSAGE": last_error}

		elif state == WebSocketPeer.STATE_CLOSED:
			if enviado and not esperar_respuesta:
				return {"TYPE": "OK"}
			var code := socket.get_close_code()
			var reason := socket.get_close_reason()
			last_error = "Conexion cerrada por TokenManager (" + str(code) + ": " + reason + ")"
			print(last_error)
			return {"TYPE": "ERROR", "MESSAGE": last_error}

		await get_tree().process_frame
		tiempo += get_process_delta_time()

	socket.close(1000, "Timeout")
	last_error = "Timeout esperando respuesta de TokenManager"
	push_warning(last_error)
	return {"TYPE": "ERROR", "MESSAGE": last_error}


func _handle_server_message(data : Dictionary) -> Array:
	match str(data.get("TYPE", "")):
		"sesion_valida", "token_renovado":
			user_name = str(data.get("NAME", user_name))
			token = str(data.get("TOKEN", token))
			last_error = ""
			return [true, str(data.get("MESSAGE", "Sesion iniciada"))]
		"registro":
			user_name = str(data.get("NAME", user_name))
			token = str(data.get("TOKEN", token))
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
		await _enviar_peticion(message)
	token = ""
	user_name = ""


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
	return [false, ""]
