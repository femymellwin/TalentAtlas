#!/usr/bin/env python3
"""Read-only MySQL schema/inventory export. This is NOT an automatic migration.

Install requirements-migration.txt. Use an account restricted to SELECT and the
metadata permissions needed for SHOW CREATE. Data exports contain personal data.
"""
import argparse
import base64
from datetime import date, datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import json
import os
from pathlib import Path
import re


def json_value(value):
    if isinstance(value, (datetime, date)):
        return {'$datetime' if isinstance(value, datetime) else '$date': value.isoformat()}
    if isinstance(value, Decimal):
        return {'$decimal': str(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {'$binary_base64': base64.b64encode(bytes(value)).decode('ascii')}
    raise TypeError(f'Unsupported database value type: {type(value).__name__}')


def quote_identifier(value):
    return '`' + value.replace('`', '``') + '`'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', required=True)
    parser.add_argument('--port', type=int, default=3306)
    parser.add_argument('--database', required=True)
    parser.add_argument('--user', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--ssl-ca', type=Path)
    parser.add_argument('--allow-insecure-local', action='store_true', help='Explicitly permit no TLS for a trusted local tunnel only')
    parser.add_argument('--export-data', action='store_true', help='Export ALL base-table rows, including user hashes and personal information')
    args = parser.parse_args()
    if not args.ssl_ca and not args.allow_insecure_local:
        parser.error('Use --ssl-ca, or explicitly --allow-insecure-local for a trusted local tunnel.')
    if args.output.exists():
        parser.error('Output already exists; choose a new private directory.')
    try:
        import pymysql
    except ImportError:
        parser.error('Install requirements-migration.txt in a virtual environment first.')
    os.umask(0o077)
    password = getpass.getpass('Read-only legacy database password: ')
    connection = pymysql.connect(host=args.host, port=args.port, user=args.user, password=password,
        database=args.database, charset='utf8mb4', autocommit=False, connect_timeout=10,
        read_timeout=120, write_timeout=30,
        ssl={'ca':str(args.ssl_ca), 'check_hostname':True} if args.ssl_ca else None)
    args.output.mkdir(mode=0o700, parents=True)
    manifest = {'created_at': datetime.now(timezone.utc).isoformat(), 'database':args.database,
        'data_requested':args.export_data, 'tables':[], 'routines':[], 'warnings':[],
        'notice':'Sensitive original data. Not a Talent Atlas migration. External resume files are not exported.'}
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute('SELECT VERSION() AS version')
            manifest['server_version'] = cursor.fetchone()['version']
            cursor.execute('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
            cursor.execute('SELECT TABLE_NAME, TABLE_TYPE, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s ORDER BY TABLE_NAME', (args.database,))
            tables = cursor.fetchall()
            for entry in tables:
                name = entry['TABLE_NAME']
                filebase = re.sub(r'[^A-Za-z0-9_-]', '_', name)[:70] + '-' + hashlib.sha256(name.encode()).hexdigest()[:8]
                cursor.execute('SHOW CREATE TABLE ' + quote_identifier(name))
                result = cursor.fetchone()
                ddl = next((v for k,v in result.items() if k.startswith('Create ')), None)
                (args.output / (filebase + '.sql')).write_text((ddl or '-- DDL not available') + ';\n', encoding='utf-8')
                report = {'name':name, 'type':entry['TABLE_TYPE'], 'engine':entry['ENGINE'], 'ddl_file':filebase+'.sql'}
                if entry['TABLE_TYPE']=='BASE TABLE' and entry['ENGINE']!='InnoDB':
                    manifest['warnings'].append(f'{name}: engine {entry["ENGINE"]} may not provide a transaction-consistent snapshot.')
                if args.export_data and entry['TABLE_TYPE']=='BASE TABLE':
                    count = 0
                    output = args.output / (filebase + '.jsonl')
                    with connection.cursor(pymysql.cursors.SSDictCursor) as stream, output.open('w', encoding='utf-8') as file:
                        stream.execute('SELECT * FROM ' + quote_identifier(name))
                        while rows := stream.fetchmany(500):
                            for row in rows:
                                file.write(json.dumps(row, ensure_ascii=False, default=json_value) + '\n')
                                count += 1
                    digest = hashlib.sha256()
                    with output.open('rb') as file:
                        for chunk in iter(lambda:file.read(1024*1024), b''):
                            digest.update(chunk)
                    report.update(data_file=output.name, rows=count, sha256=digest.hexdigest())
                manifest['tables'].append(report)
            cursor.execute('SELECT ROUTINE_NAME, ROUTINE_TYPE FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA=%s ORDER BY ROUTINE_NAME', (args.database,))
            routines = cursor.fetchall()
            for entry in routines:
                kind, name = entry['ROUTINE_TYPE'], entry['ROUTINE_NAME']
                if kind not in {'PROCEDURE','FUNCTION'}:
                    continue
                item = {'name':name, 'type':kind}
                try:
                    cursor.execute('SHOW CREATE ' + kind + ' ' + quote_identifier(name))
                    row = cursor.fetchone()
                    definition = row.get('Create ' + kind.title())
                    item['definition'] = definition
                    if not definition:
                        manifest['warnings'].append(f'{kind} {name}: definition unavailable with this account.')
                except pymysql.MySQLError as error:
                    item['error_code'] = error.args[0]
                    manifest['warnings'].append(f'{kind} {name}: SHOW CREATE denied or unsupported; export separately.')
                manifest['routines'].append(item)
        manifest['complete'] = True
    except Exception:
        manifest['complete'] = False
        raise
    finally:
        connection.rollback()
        connection.close()
        (args.output / 'manifest.json').write_text(json.dumps(manifest, indent=2, default=json_value), encoding='utf-8')
    print(f'Export completed into {args.output}. Protect/encrypt this folder; do not commit it to source control.')
    print('No database writes were performed. Check manifest warnings and collect external resume files separately.')

if __name__ == '__main__':
    main()
