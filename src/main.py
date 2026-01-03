"""Main CLI interface for Drive Organizer."""
import json
import sys
from typing import Dict, Any, List
from src.logger import logger
from src.config import get_config
from src.auth import list_available_models
from src.drive_crawler import DiscoveryEngine
from src.strategy_generator import StrategyGenerator
from src.file_analyzer import FileAnalyzer
from src.execution import ExecutionController
from src.utils import generate_dry_run_report, is_target_mime_type

config = get_config()


class DriveOrganizerCLI:
    """Main CLI for Drive Organizer."""

    def __init__(self, skip_discovery: bool = False):
        """Initialize the CLI."""
        self.discovery_engine = None
        self.strategy_generator = None
        self.file_analyzer = None
        self.execution_controller = ExecutionController()
        self.metadata_map = {}
        self.blueprint = {}
        self.proposed_changes = []
        self.skip_discovery = skip_discovery

    def cleanup(self):
        """Cleanup resources before exit."""
        if self.discovery_engine:
            logger.info("Cleaning up discovery engine...")
            self.discovery_engine.stop_background_flush()

    def print_header(self, text: str):
        """Print formatted header."""
        print(f"\n{'='*60}")
        print(f"  {text}")
        print(f"{'='*60}\n")

    def print_section(self, text: str):
        """Print formatted section."""
        print(f"\n--- {text} ---\n")

    def select_model(self) -> bool:
        """Display available models and let user select one.
        
        Returns:
            True if model was selected, False if user cancelled
        """
        self.print_header("MODEL SELECTION")
        
        try:
            print("Fetching available Gemini models...")
            models = list_available_models()
            
            if not models:
                print("⚠️  Could not retrieve models. Using default: gemini-1.5-pro")
                config.set_model("gemini-1.5-pro")
                return True
            
            print(f"Found {len(models)} available models:\n")
            for i, model in enumerate(models, 1):
                print(f"  {i}. {model}")
            
            while True:
                try:
                    choice = input(f"\nSelect model (1-{len(models)}) [default: 1]: ").strip()
                    if not choice:
                        choice = "1"
                    
                    idx = int(choice) - 1
                    if 0 <= idx < len(models):
                        selected = models[idx]
                        config.set_model(selected)
                        print(f"\n✓ Selected model: {selected}\n")
                        return True
                    else:
                        print(f"Invalid choice. Please select 1-{len(models)}")
                except ValueError:
                    print("Please enter a valid number")
        except Exception as e:
            logger.error(f"Error selecting model: {e}")
            print(f"⚠️  Error: {e}")
            print("Using default model: gemini-1.5-pro")
            config.set_model("gemini-1.5-pro")
            return True
    

    def stage_discovery(self) -> bool:
        """Execute discovery stage."""
        self.print_header("STAGE 1: DISCOVERY")
        
        # Skip discovery if flag is set and cache exists
        if self.skip_discovery:
            print("Loading metadata from cache (--skip-discovery enabled)...")
            try:
                import os
                cache_file = "data/crawl_cache.json"
                if not os.path.exists(cache_file):
                    print(f"❌ Cache file not found: {cache_file}")
                    print("Run discovery without --skip-discovery first.")
                    return False
                
                with open(cache_file, 'r') as f:
                    cache_data = json.load(f)
                    self.metadata_map = cache_data.get('metadata', {})
                
                if not self.metadata_map:
                    print("❌ Cache is empty. Run discovery without --skip-discovery first.")
                    return False
                
                # Create a minimal discovery engine for summary
                self.discovery_engine = DiscoveryEngine(metadata_map=self.metadata_map, max_workers=5)
                
                print(f"✓ Loaded {len(self.metadata_map)} items from cache")
                print("  (No API calls made - using cached data)\n")
                
            except Exception as e:
                logger.error(f"Failed to load from cache: {e}")
                print(f"❌ Error loading cache: {e}")
                return False
        else:
            print("Scanning Google Drive structure (with multi-threading)...")
            
            try:
                # Reuse existing metadata if available for speed
                existing_metadata = self.metadata_map if self.metadata_map else None
                self.discovery_engine = DiscoveryEngine(metadata_map=existing_metadata, max_workers=5)
                self.metadata_map = self.discovery_engine.crawl_parallel()
            except Exception as e:
                logger.error(f"Discovery stage failed: {e}")
                print(f"❌ Error during discovery: {e}")
                return False
        
        # Get and display summary
        try:
            summary = self.discovery_engine.get_summary()
            
            self.print_section("Discovery Summary")
            print(f"Total items found: {summary['total_items']}")
            print(f"Folders: {summary['folders']}")
            if not self.skip_discovery:
                print(f"  - Cached (skipped): {summary.get('skipped_cached_folders', 0)}")
            print(f"Protected folders (.nomodify): {summary.get('protected_folders', 0)}")
            print(f"Shortcuts to shared folders: {summary.get('shortcuts', 0)}")
            print(f"All files: {summary.get('all_files', 0)}")
            print(f"  - Extractable content (PDF/DOCX/TXT): {summary.get('extractable_files', 0)}")
            print(f"  - Other types (analyzed by name/location): {summary.get('all_files', 0) - summary.get('extractable_files', 0)}")
            print(f"Max folder depth: {summary['max_depth']} (no limit)")
            
            if summary.get('file_samples'):
                self.print_section("File Samples")
                for folder_id, samples in list(summary['file_samples'].items())[:3]:
                    folder_name = self.metadata_map.get(folder_id, {}).get("name", "Unknown")
                    print(f"\n{folder_name}:")
                    for sample in samples[:3]:
                        print(f"  - {sample['name']}")
            
            logger.info("Discovery stage completed successfully")
            return True
            
        except Exception as e:
            logger.error(f"Discovery stage failed: {e}")
            print(f"❌ Error during discovery: {e}")
            return False

    def stage_strategy(self) -> bool:
        """Execute strategy generation stage."""
        self.print_header("STAGE 2: STRATEGY GENERATION")
        print("Analyzing current structure with Gemini...")
        print("(Vector database enabled for semantic file analysis)\n")
        
        if not self.metadata_map:
            print("❌ No metadata available. Run discovery stage first.")
            return False
        
        try:
            self.strategy_generator = StrategyGenerator()
            file_samples = self.discovery_engine.get_summary().get('file_samples', {})
            self.blueprint = self.strategy_generator.generate_blueprint(
                self.metadata_map,
                file_samples
            )
            
            # Show vector store stats if available
            if self.strategy_generator.vector_store:
                stats = self.strategy_generator.vector_store.get_stats()
                print(f"\n🔍 Vector Database: {stats['files_indexed']} files indexed for semantic search")
            
            self.print_section("Generated Improvements")
            
            if self.blueprint.get('folder_renames'):
                print("\nFolder Renames:")
                for old, new in list(self.blueprint['folder_renames'].items())[:5]:
                    print(f"  '{old}' → '{new}'")
            
            if self.blueprint.get('new_folders'):
                print("\nNew Folders to Create:")
                for folder in self.blueprint['new_folders'][:5]:
                    print(f"  📁 {folder}")
            
            if self.blueprint.get('consolidations'):
                print("\nFolders to Consolidate:")
                for pair in self.blueprint['consolidations'][:5]:
                    print(f"  {pair[0]} + {pair[1]}")
            
            self.print_section("File Naming Convention")
            print(f"  {self.blueprint.get('file_naming_convention', 'Not specified')}")
            
            self.print_section("Recommendations")
            for rec in self.blueprint.get('recommendations', [])[:5]:
                print(f"  • {rec}")
            
            logger.info("Strategy generation stage completed successfully")
            return True
            
        except Exception as e:
            logger.error(f"Strategy stage failed: {e}")
            print(f"❌ Error during strategy generation: {e}")
            return False

    def stage_analysis(self) -> bool:
        """Execute file analysis stage."""
        self.print_header("STAGE 3: FILE ANALYSIS")
        
        if not self.blueprint:
            print("❌ No blueprint available. Run strategy stage first.")
            return False
        
        print("Analyzing individual files with Gemini...")
        print("(This may take a while depending on your Drive size)\n")
        
        try:
            self.file_analyzer = FileAnalyzer()
            naming_convention = self.blueprint.get('file_naming_convention', 'YYYY-MM-DD_Description')
            
            # Analyze all files (not just extractable types)
            analyzed = 0
            max_files = 50  # Increased from 20 for better coverage
            
            for file_id, metadata in list(self.metadata_map.items())[:max_files]:
                mime_type = metadata.get('mimeType', '')
                # Skip folders and shortcuts, analyze everything else
                if mime_type not in ['application/vnd.google-apps.folder', 'application/vnd.google-apps.shortcut']:
                    current_folder = metadata.get('parent_name', 'root')
                    modified_time = metadata.get('modifiedTime', 'Unknown')
                    
                    analysis = self.file_analyzer.analyze_file(
                        file_id,
                        metadata['name'],
                        metadata['mimeType'],
                        current_folder,
                        self.metadata_map,
                        naming_convention,
                        modified_time
                    )
                    
                    if analysis:
                        self.proposed_changes.append(analysis)
                        analyzed += 1
                        
                        if analyzed % 10 == 0:
                            print(f"  Analyzed {analyzed} files...")
            
            self.print_section("Analysis Summary")
            print(f"Files analyzed: {analyzed}")
            print(f"Changes proposed: {len(self.proposed_changes)}")
            
            files_to_move = sum(1 for c in self.proposed_changes if c.get('should_move'))
            files_to_rename = sum(1 for c in self.proposed_changes if c.get('should_rename'))
            
            print(f"Files to move: {files_to_move}")
            print(f"Files to rename: {files_to_rename}")
            
            if self.proposed_changes:
                self.print_section("Sample Changes")
                for change in self.proposed_changes[:3]:
                    if change.get('should_move') or change.get('should_rename'):
                        print(f"  File: {change.get('current_name')}")
                        if change.get('should_rename'):
                            print(f"    Rename → {change.get('proposed_name')}")
                        if change.get('should_move'):
                            print(f"    Move → {change.get('target_folder')}")
                        print(f"    Confidence: {change.get('confidence'):.0%}\n")
            
            logger.info(f"Analysis stage completed - {analyzed} files analyzed")
            return True
            
        except Exception as e:
            logger.error(f"Analysis stage failed: {e}")
            print(f"❌ Error during analysis: {e}")
            return False

    def stage_dry_run(self) -> bool:
        """Generate dry-run report."""
        self.print_header("STAGE 4: DRY-RUN REPORT")
        
        if not self.proposed_changes:
            print("❌ No proposed changes available.")
            return False
        
        try:
            report_file = "logs/dry_run_report.csv"
            generate_dry_run_report(self.proposed_changes, report_file)
            
            self.print_section("Dry-Run Summary")
            print(f"Total proposed changes: {len(self.proposed_changes)}")
            print(f"Report saved to: {report_file}")
            print("\nPreview of changes:")
            
            high_confidence = [c for c in self.proposed_changes if c.get('confidence', 0) >= 0.8]
            medium_confidence = [c for c in self.proposed_changes if 0.5 <= c.get('confidence', 0) < 0.8]
            
            print(f"  High confidence (≥80%): {len(high_confidence)}")
            print(f"  Medium confidence (50-80%): {len(medium_confidence)}")
            
            logger.info("Dry-run report generated successfully")
            return True
            
        except Exception as e:
            logger.error(f"Dry-run stage failed: {e}")
            print(f"❌ Error generating dry-run report: {e}")
            return False

    def stage_execution(self) -> bool:
        """Execute the reorganization."""
        self.print_header("STAGE 5: EXECUTION")
        
        if not self.proposed_changes:
            print("❌ No proposed changes available.")
            return False
        
        if config.CONFIRMATION_REQUIRED:
            self.print_section("CONFIRMATION REQUIRED")
            print(f"About to make {len(self.proposed_changes)} changes to your Google Drive.")
            print("This action will:")
            print("  • Rename files")
            print("  • Create new folder structure")
            print("  • Move files to new locations")
            print("\nAll changes are logged for potential rollback.")
            
            response = input("\nDo you want to proceed? (yes/no): ").strip().lower()
            if response != "yes":
                print("Execution cancelled.")
                return False
        
        print("Executing changes...")
        
        try:
            results = self.execution_controller.execute_changes(self.proposed_changes, self.metadata_map)
            
            self.print_section("Execution Results")
            print(f"Total changes: {results['total']}")
            print(f"Successful: {results['successful']} ✓")
            print(f"Failed: {results['failed']} ✗")
            print(f"Skipped: {results['skipped']}")
            
            if results['errors']:
                self.print_section("Errors")
                for error in results['errors'][:5]:
                    print(f"  • {error}")
            
            logger.info("Execution stage completed")
            return True
            
        except Exception as e:
            logger.error(f"Execution stage failed: {e}")
            print(f"❌ Error during execution: {e}")
            return False

    def run_interactive(self):
        """Run interactive mode with menu."""
        self.print_header("GEMINI-POWERED GOOGLE DRIVE ORGANIZER")
        
        # Select model first
        if not self.select_model():
            print("Failed to select model. Exiting.")
            return
        
        print("This tool will help you organize your Google Drive using AI analysis.\n")
        print("What would you like to do?\n")
        print("1. Run full pipeline (Discovery → Strategy → Analysis → Execution)")
        print("2. Discovery only (scan Drive structure)")
        print("3. Discovery + Strategy (scan + get recommendations)")
        print("4. Generate dry-run report")
        print("5. Execute from last analysis")
        print("0. Exit")
        
        choice = input("\nEnter your choice (0-5): ").strip()
        
        if choice == "1":
            self._run_full_pipeline()
        elif choice == "2":
            self.stage_discovery()
        elif choice == "3":
            if self.stage_discovery():
                self.stage_strategy()
        elif choice == "4":
            if not self.proposed_changes:
                print("No proposed changes. Running full analysis first...")
                self._run_full_pipeline()
            else:
                self.stage_dry_run()
        elif choice == "5":
            self.stage_execution()
        elif choice == "0":
            print("Goodbye!")
            self.cleanup()
            sys.exit(0)
        else:
            print("Invalid choice. Please try again.")

    def _run_full_pipeline(self):
        """Run the complete pipeline."""
        stages = [
            ("Discovery", self.stage_discovery),
            ("Strategy", self.stage_strategy),
            ("Analysis", self.stage_analysis),
            ("Dry-Run", self.stage_dry_run),
        ]
        
        for stage_name, stage_func in stages:
            if not stage_func():
                print(f"\n❌ Pipeline stopped at {stage_name} stage.")
                return
        
        print("\n✓ Full pipeline completed successfully!")
        print("\nYou can now:")
        print("  • Review the dry-run report in logs/dry_run_report.csv")
        print("  • Run 'Execute from last analysis' to apply changes")

    def run_full_pipeline(self):
        """Run full pipeline non-interactively."""
        return self._run_full_pipeline()


def main():
    """Main entry point."""
    import argparse
    import atexit
    
    parser = argparse.ArgumentParser(description="Gemini-powered Google Drive Organizer")
    parser.add_argument("--mode", choices=["interactive", "full", "discovery", "strategy"],
                       default="interactive", help="Execution mode")
    parser.add_argument("--model", type=str, help="Gemini model to use (use 'list' to see available models)")
    parser.add_argument("--dry-run", action="store_true", help="Don't make actual changes")
    parser.add_argument("--skip-confirmation", action="store_true", help="Skip execution confirmation")
    parser.add_argument("--skip-discovery", action="store_true", 
                       help="Skip discovery and load metadata from cache (no API calls)")
    parser.add_argument("--reauth", action="store_true", 
                       help="Force re-authentication with updated OAuth scopes for full Drive access")
    parser.add_argument("--debug", action="store_true", 
                       help="Enable debug mode to show AI prompts and responses")
    
    # Vector store commands
    parser.add_argument("--vector-search", type=str, metavar="QUERY",
                       help="Semantic search for files (e.g., 'invoices', 'photos')")
    parser.add_argument("--vector-stats", action="store_true",
                       help="Show vector database statistics")
    parser.add_argument("--clear-vectors", action="store_true",
                       help="Clear all vector embeddings")
    
    args = parser.parse_args()
    
    # Handle model listing
    if args.model == "list":
        print("Available Gemini models:")
        models = list_available_models()
        for model in models:
            print(f"  • {model}")
        return
    
    # Handle vector store commands
    if args.vector_search:
        from src.vector_store import GeminiVectorStore
        vector_store = GeminiVectorStore()
        results = vector_store.search_similar_files(args.vector_search, limit=10)
        print(f"\n🔍 Semantic search results for '{args.vector_search}':\n")
        for i, result in enumerate(results, 1):
            print(f"{i}. {result['name']} ({result['similarity']:.0%} match)")
            print(f"   Location: {result['parent_folder']}")
            print(f"   Type: {result['mime_type']}\n")
        return
    
    if args.vector_stats:
        from src.vector_store import GeminiVectorStore
        vector_store = GeminiVectorStore()
        stats = vector_store.get_stats()
        print("\n📊 Vector Database Statistics:\n")
        print(f"  Files indexed: {stats['files_indexed']}")
        print(f"  Folders indexed: {stats['folders_indexed']}")
        print(f"  Database path: {stats['db_path']}\n")
        return
    
    if args.clear_vectors:
        from src.vector_store import GeminiVectorStore
        vector_store = GeminiVectorStore()
        response = input("⚠️  Clear all vector embeddings? This cannot be undone. (yes/no): ")
        if response.lower() == "yes":
            vector_store.clear()
            print("✓ Vector database cleared\n")
        else:
            print("Cancelled\n")
        return
    
    # Handle re-authentication
    if args.reauth:
        import os
        token_file = "token.json"
        if os.path.exists(token_file):
            os.remove(token_file)
            print("✓ Removed existing token.json")
        print("\nThe OAuth scopes have been updated to request full Drive access.")
        print("You will be prompted to re-authenticate when you run the tool.\n")
        return
    
    # Apply CLI overrides
    if args.debug:
        import os
        os.environ['DEBUG_MODE'] = 'true'
    
    if args.dry_run:
        config.DRY_RUN_MODE = True
    if args.skip_confirmation:
        config.CONFIRMATION_REQUIRED = False
    if args.model:
        config.set_model(args.model)
    
    cli = DriveOrganizerCLI(skip_discovery=args.skip_discovery)
    
    # Register cleanup handler
    atexit.register(cli.cleanup)
    
    if args.mode == "interactive":
        cli.run_interactive()
    elif args.mode == "full":
        # Select model if not provided via CLI
        if not args.model:
            if not cli.select_model():
                return
        cli.run_full_pipeline()
    elif args.mode == "discovery":
        cli.stage_discovery()
    elif args.mode == "strategy":
        if cli.stage_discovery():
            cli.stage_strategy()


if __name__ == "__main__":
    main()
