import { NextRequest, NextResponse } from 'next/server';
const { Trino } = require('trino-client');

export async function GET(req: NextRequest) {
  const trino = Trino.create({
    server: `http://${process.env.TRINO_HOST || 'localhost'}:${process.env.TRINO_PORT || '8080'}`,
    user: process.env.TRINO_USER || 'trino',
    catalog: process.env.TRINO_CATALOG || 'hive',
    schema: process.env.TRINO_SCHEMA || 'demo',
  });

  const query = req.nextUrl.searchParams.get('query');
  if (!query) {
    return NextResponse.json({ error: 'No query provided' }, { status: 400 });
  }

  try {
    const iter = await trino.query(query);
    const rows = [];
    for await (const queryResult of iter) {
      if (queryResult.data) {
        rows.push(...queryResult.data);
      }
    }
    return NextResponse.json({ rows });
  } catch (error: any) {
    console.error('Trino query error:', error);
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
}
