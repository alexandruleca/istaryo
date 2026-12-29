"""Connectors: services the person signs in to, which agents read through Istaryo.

A connector is a remote MCP server: Gmail, Google Calendar, or one the person
adds by its address. The person signs in once, in their browser, and every
client that runs Istaryo's own MCP server can then read from it with the
``connectors`` tool. Where the person allows it, ``connector_change`` asks
them for a change there, which only they approve.

``catalog`` has the services Istaryo knows, ``oauth`` speaks to authorization
servers, ``store`` keeps the list and the sign-ins, ``sign_in`` waits for the
browser to come back, ``calls`` lists and calls a connector's tools,
``changes`` holds what agents ask to change until the person decides, and
``paired`` reads through a connector signed in to on another device.
"""
