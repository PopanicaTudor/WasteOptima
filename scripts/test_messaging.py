"""Verify MQTT and AMQP interoperability against the local RabbitMQ broker."""

import json
import logging
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Queue
from uuid import uuid4

EXCHANGE = "amq.topic"
TIMEOUT_SECONDS = 5
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class SmokeTestError(Exception):
    """A failure with a message safe to print."""


def wait_for_result(results, operation):
    try:
        return results.get(timeout=TIMEOUT_SECONDS)
    except Empty:
        raise SmokeTestError(f"Timed out waiting for {operation}.") from None


@contextmanager
def mqtt_connection(host, port, username, password, test_id):
    import paho.mqtt.client as mqtt

    connack = Queue()

    def on_connect(_client, _userdata, _flags, reason_code, _properties):
        connack.put(reason_code)

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"wasteoptima-{test_id}",
        clean_session=True,
        protocol=mqtt.MQTTv311,
        reconnect_on_failure=False,
    )
    client.username_pw_set(username, password)
    client.connect_timeout = TIMEOUT_SECONDS
    client.on_connect = on_connect

    try:
        if client.connect(host, port) != mqtt.MQTT_ERR_SUCCESS:
            raise SmokeTestError("Could not start the MQTT connection.")
        if client.loop_start() != mqtt.MQTT_ERR_SUCCESS:
            raise SmokeTestError("Could not start the MQTT network loop.")
        if wait_for_result(connack, "MQTT connection confirmation").is_failure:
            raise SmokeTestError("The broker rejected the MQTT connection.")
        yield client
    finally:
        try:
            client.disconnect()
        finally:
            client.loop_stop()


def verify_mqtt_to_amqp(client, channel, test_id):
    topic = f"wasteoptima/tests/{test_id}/telemetry"
    routing_key = topic.replace("/", ".")
    payload = {"test_id": test_id, "type": "telemetry"}
    deliveries = Queue()

    def on_delivery(_channel, method, _properties, body):
        deliveries.put((method, body))

    declaration = channel.queue_declare(
        queue="", exclusive=True, auto_delete=True, timeout=TIMEOUT_SECONDS
    )
    queue_name = declaration.method.queue
    channel.queue_bind(
        exchange=EXCHANGE, queue=queue_name, routing_key=routing_key, timeout=TIMEOUT_SECONDS
    )
    consumer_tag = channel.basic_consume(queue_name, on_delivery, timeout=TIMEOUT_SECONDS)

    publication = client.publish(topic, json.dumps(payload), qos=1)
    publication.wait_for_publish(timeout=TIMEOUT_SECONDS)
    if not publication.is_published():
        raise SmokeTestError("Timed out waiting for MQTT publication confirmation.")

    method, body = wait_for_result(deliveries, "AMQP delivery")
    if method.routing_key != routing_key or json.loads(body) != payload:
        raise SmokeTestError("The AMQP routing key or JSON payload did not match.")
    channel.basic_ack(method.delivery_tag)
    channel.basic_cancel(consumer_tag, timeout=TIMEOUT_SECONDS)


def verify_amqp_to_mqtt(client, channel, test_id):
    topic = f"wasteoptima/tests/{test_id}/commands"
    routing_key = topic.replace("/", ".")
    payload = {"test_id": test_id, "type": "command"}
    subscriptions = Queue()
    messages = Queue()

    def on_subscribe(_client, _userdata, message_id, reason_codes, _properties):
        subscriptions.put((message_id, reason_codes))

    def on_message(_client, _userdata, message):
        messages.put(message)

    client.on_subscribe = on_subscribe
    client.on_message = on_message

    result, message_id = client.subscribe(topic, qos=1)
    if result:
        raise SmokeTestError("Could not send the MQTT subscription.")
    confirmed_id, reason_codes = wait_for_result(subscriptions, "MQTT subscription confirmation")
    if confirmed_id != message_id or reason_codes != [1]:
        raise SmokeTestError("The broker did not grant the MQTT QoS 1 subscription.")

    channel.basic_publish(exchange=EXCHANGE, routing_key=routing_key, body=json.dumps(payload))
    message = wait_for_result(messages, "MQTT delivery")
    if message.topic != topic or json.loads(message.payload) != payload:
        raise SmokeTestError("The MQTT topic or JSON payload did not match.")


def main():
    # Keep the optional messaging dependencies out of backend pytest collection.
    try:
        import pika
        from dotenv import load_dotenv
        import paho.mqtt.client
    except ImportError:
        print("FAIL: Install dependencies from requirements-messaging.txt.", file=sys.stderr)
        return 1

    # Report library failures by stage without logging connection details.
    logging.getLogger("pika").setLevel(logging.CRITICAL + 1)
    phase = "local configuration"
    try:
        load_dotenv(ENV_FILE)
        host = os.getenv("RABBITMQ_HOST", "127.0.0.1")
        username = os.getenv("RABBITMQ_DEFAULT_USER")
        password = os.getenv("RABBITMQ_DEFAULT_PASS")
        if not username or not password:
            raise SmokeTestError("Set RABBITMQ_DEFAULT_USER and RABBITMQ_DEFAULT_PASS.")
        mqtt_port = int(os.getenv("RABBITMQ_MQTT_PORT", "1883"))
        parameters = pika.ConnectionParameters(
            host=host,
            port=int(os.getenv("RABBITMQ_AMQP_PORT", "5672")),
            credentials=pika.PlainCredentials(username, password),
            connection_attempts=1,
            socket_timeout=TIMEOUT_SECONDS,
            stack_timeout=2 * TIMEOUT_SECONDS,
            blocked_connection_timeout=TIMEOUT_SECONDS,
            heartbeat=TIMEOUT_SECONDS,
        )
        test_id = uuid4().hex

        phase = "AMQP connection and authentication"
        with pika.Connection(
            parameters,
            timeout=2 * TIMEOUT_SECONDS,
            work_queue_put_timeout=TIMEOUT_SECONDS,
            shutdown_drain_timeout=TIMEOUT_SECONDS,
        ) as connection:
            channel = connection.channel(timeout=TIMEOUT_SECONDS)
            phase = "MQTT connection and authentication"
            with mqtt_connection(host, mqtt_port, username, password, test_id) as client:
                phase = "MQTT to AMQP"
                verify_mqtt_to_amqp(client, channel, test_id)
                print("PASS: MQTT to AMQP.")
                phase = "AMQP to MQTT"
                verify_amqp_to_mqtt(client, channel, test_id)
                print("PASS: AMQP to MQTT.")
                phase = "connection cleanup"
    except SmokeTestError as error:
        print(f"FAIL ({phase}): {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, pika.exceptions.AMQPError):
        print(f"FAIL ({phase}): Check the broker status and local settings.", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
