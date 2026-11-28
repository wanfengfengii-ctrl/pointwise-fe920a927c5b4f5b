from editor.routes import Route
from records import BusinessError


class HallCatalog:
    def __init__(self, mounts):
        self.mounts = mounts

    def initialize(self):
        with self.mounts.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS catalog (
                    stop_id TEXT PRIMARY KEY,
                    text TEXT NOT NULL
                )
            ''')

    def store_catalog(self, connection, texts):
        connection.executemany('INSERT INTO catalog (stop_id, text) VALUES (?, ?)', texts.items())

    def read_text(self, connection, stop_id):
        row = connection.execute('SELECT text FROM catalog WHERE stop_id = ?', (stop_id,)).fetchone()
        if row is None:
            raise BusinessError('local_text_missing', 409, stop_id=stop_id)
        return row['text']

    def read_route(self, mounted):
        return Route.from_record(mounted.package.route)

    def read_catalog(self, connection):
        return {row['stop_id']: row['text'] for row in connection.execute('SELECT stop_id, text FROM catalog')}
