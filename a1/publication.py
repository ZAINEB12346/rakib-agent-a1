"""Publication des contraintes vers A7 : requête HTTP ou bus MQTT (les deux transports cités par le contrat d'interface).
Rien n'est publié si une région a une erreur de conformité. Les secrets viennent de l'environnement, jamais d'un fichier."""
import json, os, time, urllib.error, urllib.request

class PublicationImpossible(RuntimeError):
    pass

def messages(res):
    """Messages à publier pour une région ; l'extension reste séparée tant qu'A7 ne l'a pas adoptée."""
    if not res["valide"]:
        raise PublicationImpossible(f"{res['region']} : résultats invalides, publication refusée")
    return [m for m in (res["legal_constraints"], res.get("extension_provisoire")) if m]

def _chiffre(ok, quoi):
    if not ok and os.environ.get("A1_AUTORISER_NON_CHIFFRE") != "1":
        raise PublicationImpossible(f"{quoi} non chiffré. Utiliser TLS, ou A1_AUTORISER_NON_CHIFFRE=1 sur un réseau Docker interne de test.")

def par_http(msgs, url, jeton=None, essais=3, attente=1.0):
    _chiffre(url.startswith("https://"), "HTTP")
    for m in msgs:
        corps = json.dumps(m, ensure_ascii=False).encode("utf-8")
        entetes = {"Content-Type": "application/json; charset=utf-8"}
        if m.get("message_id"):
            entetes["Idempotency-Key"] = m["message_id"]
        if jeton:
            entetes["Authorization"] = f"Bearer {jeton}"
        for n in range(1, essais + 1):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data=corps, headers=entetes, method="POST"), timeout=10):
                    break
            except urllib.error.HTTPError as e:
                if e.code < 500 or n == essais:      # une erreur 4xx ne se corrige pas en réessayant
                    raise PublicationImpossible(f"A7 a répondu {e.code} à {m['type']}") from e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if n == essais:
                    raise PublicationImpossible(f"A7 injoignable après {essais} essais : {e}") from e
            time.sleep(attente * 2 ** (n - 1))
    return len(msgs)

def par_mqtt(msgs, region, hote, port=None, tls=True, utilisateur=None, mot_de_passe=None, sujet="rakib/{type}/{region}", delai=10):
    import paho.mqtt.client as mqtt
    _chiffre(tls, "MQTT")
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
    if tls:
        c.tls_set()
    if utilisateur:
        c.username_pw_set(utilisateur, mot_de_passe)
    refus = []
    c.on_connect = lambda cl, u, f, code, p: refus.append(str(code)) if code.is_failure else None
    try:
        c.connect(hote, port or (8883 if tls else 1883), keepalive=30)
    except OSError as e:
        raise PublicationImpossible(f"broker MQTT injoignable : {e}") from e
    c.loop_start()
    try:
        # retain : un agent qui se connecte plus tard reçoit quand même les dernières contraintes.
        infos = [c.publish(sujet.format(type=m["type"], region=region), json.dumps(m, ensure_ascii=False).encode("utf-8"), qos=1, retain=True) for m in msgs]
        limite = time.monotonic() + delai
        while not all(i.rc == 0 and i.is_published() for i in infos):
            if refus:
                raise PublicationImpossible(f"broker MQTT : connexion refusée ({refus[0]})")
            if time.monotonic() > limite:
                raise PublicationImpossible("broker MQTT : pas d'accusé de réception")
            time.sleep(0.05)
    finally:
        c.disconnect()
        c.loop_stop()
    return len(msgs)

def depuis_environnement(res, transport):
    e, msgs = os.environ, messages(res)
    if transport == "http":
        if not e.get("A1_A7_URL"):
            raise PublicationImpossible("A1_A7_URL n'est pas défini")
        return par_http(msgs, e["A1_A7_URL"], e.get("A1_A7_JETON"))
    if not e.get("A1_MQTT_HOTE"):
        raise PublicationImpossible("A1_MQTT_HOTE n'est pas défini")
    return par_mqtt(msgs, res["region"], e["A1_MQTT_HOTE"], int(e["A1_MQTT_PORT"]) if e.get("A1_MQTT_PORT") else None, e.get("A1_MQTT_TLS", "1") == "1",
                    e.get("A1_MQTT_UTILISATEUR"), e.get("A1_MQTT_MOT_DE_PASSE"), e.get("A1_MQTT_SUJET", "rakib/{type}/{region}"))
