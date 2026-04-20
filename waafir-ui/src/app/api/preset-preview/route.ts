import { NextRequest, NextResponse } from 'next/server';
import fs from 'fs/promises';
import path from 'path';

export async function GET(req: NextRequest) {
  const preset = req.nextUrl.searchParams.get('preset');
  const type = req.nextUrl.searchParams.get('type');

  if (!preset || !type) {
    return NextResponse.json({ error: 'Missing parameters' }, { status: 400 });
  }

  try {
    const presetPath = path.join(process.cwd(), 'public', 'presets', preset, `${type}.csv`);
    const fileBuffer = await fs.readFile(presetPath);
    const csvContent = fileBuffer.toString();
    
    // Parse CSV to simple array of arrays for table display
    const lines = csvContent.split('\n');
    const rows = lines.filter(line => line.trim()).map(line => {
      // Very basic CSV parsing (doesn't handle quoted commas, but good for demo data)
      return line.split(',').map(cell => cell.trim());
    });

    return NextResponse.json({ 
      preset, 
      type, 
      headers: rows[0], 
      data: rows.slice(1, 21) // Limit to 20 rows for preview
    });
  } catch (error: any) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
}
