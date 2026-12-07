class_name Session

extends Node

@export var tk_manager_url : String = "ws://cimsi-token_token-manager:8765"
var socket := WebSocketPeer.new()
var is_connected : bool = false

var token = ""
var user_name = ""

func connection():
	print("Conectandose a " + tk_manager_url)
	# Si la conexión no es exitosa, se detiene el proceso del juego
	var err = socket.connect_to_url(tk_manager_url)
	set_process(true) # Hace que connection se siga ejecutando
	if err != OK:
		print("No se ha podido conectar")
		set_process(false)
		return false
	
	return true

func _process(delta: float) -> void:
	socket.poll() # process packets
	
	var state = socket.get_ready_state()

	# Si la conexión está abierta se mantiene intercambiando paquetes con el servidor, cuando se cierra, termina el proceso del juego
	if state == WebSocketPeer.STATE_OPEN:
		if not is_connected:
			is_connected = true
			var aux = PackedByteArray()
			print("Conectado al servidor existosamente")
			var message : Dictionary=  {}
			message["TYPE"] = "CONNECTION_INFO" # mandar token de sesion al servidor
			message["TOKEN"] = SessionManager.token
			socket.send(JSON.stringify(message).to_utf8_buffer())

		while socket.get_available_packet_count() > 0:
			var packet = socket.get_packet()
			var text_data = packet.get_string_from_utf8()
			_handle_server_message(text_data) # parsear metodos del string a json
	
	elif state == WebSocketPeer.STATE_CLOSING:
		pass
	
	elif state == WebSocketPeer.STATE_CLOSED:
		var code = socket.get_close_code()
		var reason = socket.get_close_reason()
		print("Conexion cerrada (" + str(code) + ": " + reason + " )")
		is_connected = false
		set_process(false)

func wait_message(timeout_seg := 5.0) -> String: # Si no recibe conexión en 5 segundos, 
	var tiempo := 0.0
	while tiempo < timeout_seg:
		socket.poll()
		var state := socket.get_ready_state()

		if state != WebSocketPeer.STATE_OPEN:
			push_warning("WebSocket cerrado o no abierto durante wait_message(). Estado: %s" % state)
			return ""

		if socket.get_available_packet_count() > 0:
			var packet := socket.get_packet()
			return packet.get_string_from_utf8()

		await get_tree().process_frame
		tiempo += get_process_delta_time()

	push_warning("Timeout esperando respuesta del servidor WebSocket.")
	return ""

func _handle_server_message(json_string : String):
	var data = JSON.parse_string(json_string)
	
	if data == null:
		print("Error parseando")
		return
	match data.get("TYPE"): # type dice el tipo de json que llega
		"sesion_valida":
			user_name = data.get("NAME")
			token = data.get("TOKEN")
			return [true,data.get("MESSAGE")]
		"ERROR":
			return [false,data.get("MESSAGE")]
		"token_valido":
			pass #guardamos el nombre el usuario
		"registro":
			user_name = data.get("NAME")
			token = data.get("TOKEN")
			return [true,"Registro completado con exito"]


func login(username : String , password : String):
	var message : Dictionary=  {}
	message["ACTION"] = "iniciar_sesion"
	message["TOKEN"] = token
	message["NAME"] = username
	message["PASSWORD"] = password
	socket.send(JSON.stringify(message).to_utf8_buffer())
	var data = await wait_message()
	print(data[1])
	return data[0]
	


func signin(username : String, password : String,email):
	connection()
	socket.poll() # Comprueba conexión abierta
	if socket.get_ready_state() != WebSocketPeer.STATE_OPEN:
		var reconectado := await esperar_conexion()
		if not reconectado:
			print("no reconectado")
			return false
	var message : Dictionary=  {} # Crea el mensaje
	message["ACTION"] = "registro"
	message["EMAIL"] = email
	message["NAME"] = username
	message["PASSWORD"] = password
	socket.send(JSON.stringify(message).to_utf8_buffer())
	var respuesta := await wait_message()
	return respuesta != ""
	
func esperar_conexion(timeout_seg := 5.0) -> bool:
	var tiempo := 0.0
	while socket.get_ready_state() == WebSocketPeer.STATE_CONNECTING:
		socket.poll()
		await get_tree().process_frame
		tiempo += get_process_delta_time()
		if tiempo >= timeout_seg:
			push_warning("Timeout esperando a que el WebSocket abra la conexión.")
			return false
	return socket.get_ready_state() == WebSocketPeer.STATE_OPEN	

func logout():
	var message : Dictionary=  {}
	message["ACTION"] = "cerrar_sesion"
	message["TOKEN"] = token
	socket.send(JSON.stringify(message).to_utf8_buffer())
	
	
	
func check_session() -> Array[Variant]:
	socket.poll()
	# Este if se encarga de asegurar que la conexión este abierta
	if socket.get_ready_state() != WebSocketPeer.STATE_OPEN:
		var conecto := await esperar_conexion()
		if not conecto:
			return [false, ""]
	var message : Dictionary=  {}
	message["ACTION"] = "validar_token"
	socket.send(JSON.stringify(message).to_utf8_buffer())
	var data = await wait_message()
	var respuesta = [data.get("VALID"),data.get("NAME")]
	_handle_server_message(data)
	return respuesta
