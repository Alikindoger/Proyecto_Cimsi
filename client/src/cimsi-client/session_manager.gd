class_name Session
extends Node

@export var server_url: String = "ws://127.0.0.1:18081/tokens"

var token := ""
var user_name := ""


func _solicitar(mensaje: Dictionary) -> Dictionary:
	var peer := WebSocketPeer.new()
	if peer.connect_to_url(server_url) != OK:
		return {"MESSAGE": "No se pudo conectar a Token Manager"}

	var limite := Time.get_ticks_msec() + 8000
	var enviado := false
	while Time.get_ticks_msec() < limite:
		peer.poll()
		var estado := peer.get_ready_state()
		if estado == WebSocketPeer.STATE_OPEN and not enviado:
			if peer.send_text(JSON.stringify(mensaje)) != OK:
				peer.close()
				return {"MESSAGE": "No se pudo enviar la solicitud"}
			enviado = true

		if enviado and peer.get_available_packet_count() > 0:
			var respuesta: Variant = JSON.parse_string(peer.get_packet().get_string_from_utf8())
			if estado == WebSocketPeer.STATE_OPEN:
				peer.close()
			if respuesta is Dictionary:
				return respuesta
			return {"MESSAGE": "Respuesta no válida de Token Manager"}

		if estado == WebSocketPeer.STATE_CLOSED:
			return {"MESSAGE": "La conexión se cerró sin respuesta"}
		await get_tree().process_frame

	peer.close()
	return {"MESSAGE": "Token Manager no respondió a tiempo"}


func _guardar_sesion(respuesta: Dictionary, tipos_validos: Array) -> bool:
	var nuevo_token: Variant = respuesta.get("TOKEN")
	if respuesta.get("TYPE") not in tipos_validos or not nuevo_token is String:
		print(respuesta.get("MESSAGE", "No se pudo iniciar la sesión"))
		return false
	if nuevo_token.is_empty():
		return false
	token = nuevo_token
	user_name = str(respuesta.get("NAME", ""))
	return true


func login(usuario: String, clave: String) -> bool:
	var respuesta := await _solicitar({
		"ACTION": "iniciar_sesion", "NAME": usuario, "PASSWORD": clave
	})
	return _guardar_sesion(respuesta, ["sesion_valida", "token_renovado"])


func signin(usuario: String, clave: String, correo: String) -> bool:
	var mensaje := {"ACTION": "registro", "NAME": usuario, "PASSWORD": clave}
	if not correo.is_empty():
		mensaje["EMAIL"] = correo
	var respuesta := await _solicitar(mensaje)
	return _guardar_sesion(respuesta, ["registro"])


func check_session() -> Array:
	if token.is_empty():
		return [false, ""]
	var respuesta := await _solicitar({"ACTION": "validar_token", "TOKEN": token})
	if respuesta.get("VALID") == true:
		user_name = str(respuesta.get("NAME", ""))
		return [true, user_name]
	return [false, ""]


func singout() -> void:
	token = ""
	user_name = ""
